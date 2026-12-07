"""IFOV job format v1: explicit little-endian 32-byte header, 48-byte points.

File preparation only. This module never opens ADS, EtherCAT or a PLC runtime.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import csv
import hashlib
import json
import math
from pathlib import Path
import struct
import zlib

MAGIC = 0x564F4649  # b'IFOV'
VERSION = 1
MAX_POINTS = 16384
HEADER = struct.Struct('<IHHHHIIIII')
POINT = struct.Struct('<5dHBBI')
assert HEADER.size == 32 and POINT.size == 48


@dataclass(frozen=True)
class JobPoint:
    axis_pos: float
    axis_vel: float
    axis_acc: float
    galvo_x: float
    galvo_y: float
    segment: int
    laser: int
    valid: int
    source_index: int

    def validate(self, expected_index):
        values = (self.axis_pos, self.axis_vel, self.axis_acc, self.galvo_x, self.galvo_y)
        if not all(math.isfinite(v) and abs(v) <= 1e6 for v in values):
            raise ValueError(f'第 {expected_index} 点存在非有限或超出格式范围的数值')
        if self.source_index != expected_index or self.valid != 1 or self.laser not in (0, 1):
            raise ValueError(f'第 {expected_index} 点的索引/valid/laser 无效')
        if self.laser and not 1 <= self.segment <= 65535:
            raise ValueError(f'第 {expected_index} 点出光区间号无效')
        if not self.laser and self.segment != 0:
            raise ValueError(f'第 {expected_index} 点关光时区间号应为零')


@dataclass
class Job:
    cycle_us: int
    points: list[JobPoint]
    job_id: int = 0

    def validate(self):
        if self.cycle_us != 1000:
            raise ValueError('当前 TwinCAT 模板固定 1000 μs；请先在规划软件选择 1 ms')
        if not 2 <= len(self.points) <= MAX_POINTS:
            raise ValueError(f'点数须为 2～{MAX_POINTS}')
        for i, point in enumerate(self.points):
            point.validate(i)
        for point in (self.points[0], self.points[-1]):
            if point.laser or abs(point.axis_vel) > .01:
                raise ValueError('首尾必须关光，且长轴给定速度绝对值不超过 0.01 mm/s')

    def pack(self):
        self.validate()
        payload = b''.join(POINT.pack(*asdict(p).values()) for p in self.points)
        crc = zlib.crc32(payload) & 0xffffffff
        ident = self.job_id or crc or 1
        flags = int(any(p.laser for p in self.points))
        return HEADER.pack(MAGIC, VERSION, HEADER.size, POINT.size, flags,
                           len(self.points), self.cycle_us, len(payload), crc, ident)+payload

    @classmethod
    def unpack(cls, data):
        if len(data) < HEADER.size:
            raise ValueError('作业头被截断')
        magic, version, hsize, psize, flags, count, cycle, size, crc, ident = HEADER.unpack_from(data)
        if (magic, version, hsize, psize) != (MAGIC, VERSION, HEADER.size, POINT.size):
            raise ValueError('作业格式、版本或记录长度不匹配')
        if flags & ~1 or ident == 0 or size != count*POINT.size or len(data) != HEADER.size+size:
            raise ValueError('作业长度、标志或作业号无效')
        if count > MAX_POINTS:
            raise ValueError('作业点数超过 PLC 缓冲区容量')
        payload = data[HEADER.size:]
        if zlib.crc32(payload) & 0xffffffff != crc:
            raise ValueError('作业 CRC32 校验失败')
        result = cls(cycle, [JobPoint(*POINT.unpack_from(payload, i*POINT.size)) for i in range(count)], ident)
        result.validate()
        if bool(flags & 1) != any(p.laser for p in result.points):
            raise ValueError('出光请求标志与数据不一致')
        return result

    @classmethod
    def from_csv(cls, path):
        path = Path(path)
        with path.open(encoding='utf-8-sig', newline='') as stream:
            reader = csv.DictReader(stream)
            required = {'cycle_index', 'time_us', 'cycle_us', 'axis_x_mm', 'axis_vx_mm_s', 'axis_ax_mm_s2',
                        'galvo_x_mm', 'galvo_y_mm', 'laser_request', 'laser_on', 'valid'}
            if not required.issubset(reader.fieldnames or []):
                raise ValueError('CSV 缺少周期序列字段：'+', '.join(sorted(required-set(reader.fieldnames or []))))
            points, cycle, segment, previous = [], None, 0, 0
            for i, row in enumerate(reader):
                if i >= MAX_POINTS:
                    raise ValueError('点数超过 PLC 缓冲区容量')
                step = int(row['cycle_us'])
                if cycle is None:
                    cycle = step
                if int(row['cycle_index']) != i or step != cycle or int(row['time_us']) != i*cycle:
                    raise ValueError(f'第 {i} 行周期或索引不连续')
                laser, request, valid = int(row['laser_on']), int(row['laser_request']), int(row['valid'])
                if laser not in (0, 1) or request not in (0, 1) or laser > request or valid != 1:
                    raise ValueError(f'第 {i} 行未通过离线约束或激光字段无效')
                if laser and not previous:
                    segment += 1
                    if segment > 65535:
                        raise ValueError('连续加工区间超过 UINT 容量')
                values = [float(row[key]) for key in ('axis_x_mm', 'axis_vx_mm_s', 'axis_ax_mm_s2', 'galvo_x_mm', 'galvo_y_mm')]
                point = JobPoint(*values, segment if laser else 0, laser, valid, i)
                point.validate(i)
                points.append(point)
                previous = laser
        job = cls(cycle or 0, points)
        job.validate()
        return job


def prepare_file(csv_path, output):
    csv_path, output = Path(csv_path), Path(output)
    job = Job.from_csv(csv_path)
    data = job.pack()
    verified = Job.unpack(data)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(data)
    summary = dict(format='IFOV-JOB-v1', bytes=len(data), header_bytes=HEADER.size, point_bytes=POINT.size,
                   points=len(job.points), cycle_us=job.cycle_us, job_id=verified.job_id,
                   payload_crc32=f'{zlib.crc32(data[HEADER.size:]) & 0xffffffff:08X}',
                   csv_source=str(csv_path.resolve()), csv_sha256=hashlib.sha256(csv_path.read_bytes()).hexdigest(),
                   job_sha256=hashlib.sha256(data).hexdigest(),
                   laser_request_points=sum(p.laser for p in job.points),
                   mark_intervals=max(p.segment for p in job.points),
                   power_in_file=False, hardware_activated=False,
                   segment_semantics='Derived contiguous laser_on intervals, not recovered SVG/NC semantic segment IDs',
                   units=dict(position='mm', velocity='mm/s', acceleration='mm/s^2', time='us'))
    output.with_suffix('.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return summary

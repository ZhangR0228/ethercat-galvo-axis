"""Fixture coordinates taught from the closed-loop Axis_X feedback."""
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import math
from pathlib import Path
import tempfile

from .job_format import Job
from .protocol import Request, set_path

MIN_TEACH_DISTANCE = 0.05


@dataclass(frozen=True)
class WorkFrame:
    target: str
    origin: float
    positive_point: float
    width: float
    height: float

    def __post_init__(self):
        numbers = (self.origin, self.positive_point, self.width, self.height)
        if not all(math.isfinite(value) and abs(value) <= 1e6 for value in numbers):
            raise ValueError('示教坐标和幅面须为有效毫米数')
        if self.width <= 0 or self.height <= 0:
            raise ValueError('加工幅面的 X 长度、Y 宽度必须大于零')
        if abs(self.positive_point - self.origin) < MIN_TEACH_DISTANCE - 1e-9:
            raise ValueError('正向点与原点至少相隔 0.05 mm')

    @property
    def sign(self):
        return 1 if self.positive_point > self.origin else -1

    def work_x(self, machine_x):
        return self.sign * (machine_x - self.origin)

    def estimate_spot(self, machine_x, galvo_x, galvo_y):
        return self.work_x(machine_x + galvo_x), galvo_y

    def check_travel(self, low, high):
        end = self.origin + self.sign * self.width
        if not (low <= self.origin <= high and low <= end <= high):
            raise ValueError(f'示教 X 范围 {self.origin:g} 到 {end:g} mm 超出长轴行程 {low:g} 到 {high:g} mm')

    def transform(self, job, axis_base, low, high):
        self.check_travel(low, high)
        points = []
        half_height = self.height / 2
        for index, point in enumerate(job.points):
            x = point.axis_pos + point.galvo_x
            y = point.galvo_y
            if not (-1e-8 <= x <= self.width + 1e-8 and abs(y) <= half_height + 1e-8):
                raise ValueError(f'第 {index + 1} 点 X={x:.5g}、Y={y:.5g} mm 超出加工幅面')
            machine_x = self.origin + self.sign * point.axis_pos
            if not low <= machine_x <= high:
                raise ValueError(f'第 {index + 1} 点的长轴位置 {machine_x:.5g} mm 超出机床行程')
            points.append(replace(point, axis_pos=machine_x - axis_base,
                                  axis_vel=self.sign * point.axis_vel,
                                  axis_acc=self.sign * point.axis_acc,
                                  galvo_x=self.sign * point.galvo_x))
        return Job(job.cycle_us, points)


def load_frame(path, target):
    try:
        fields = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    frame = WorkFrame(**fields)
    return frame if frame.target == target else None


def save_frame(path, frame):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        json.dump(asdict(frame), stream, ensure_ascii=False, indent=2)
    try:
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def generate_job(source, frame, axis_base, low, high):
    source = Path(source).resolve()
    if source.name.startswith('ifov_taught_'):
        raise ValueError('请选择原始 .ifov 作业，避免重复套用示教坐标')
    job = Job.unpack(source.read_bytes())
    payload = frame.transform(job, axis_base, low, high).pack()
    digest = hashlib.sha256(payload).hexdigest()
    output = source.with_name(f'ifov_taught_{digest[:20]}.ifov')
    set_path(Request.new(), str(output))
    if output.exists():
        if output.read_bytes() != payload:
            raise ValueError('同名示教作业内容已被修改，请移走该文件再装载')
    else:
        with output.open('xb') as stream:
            stream.write(payload)
    return str(output)

"""Operator settings stored locally. Runtime permissions are kept in the PLC."""

import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def validate_area(values):
    area = tuple(float(value) for value in values)
    xmin, xmax, ymin, ymax = area
    if (not all(math.isfinite(value) and abs(value) <= 1e6 for value in area)
            or not (xmin <= 0 <= xmax and ymin <= 0 <= ymax and xmin < xmax and ymin < ymax)):
        raise ValueError('请输入有效的 X/Y 边界。各轴下限须小于上限，范围须包含 0。')
    return area


def validate_axis_limits(values):
    try:
        bounds = tuple(float(value) for value in values)
        xmin, xmax, ymin, ymax = bounds
    except (TypeError, ValueError) as error:
        raise ValueError('请输入 X/Y 两轴的行程下限和上限。') from error
    if (not all(math.isfinite(value) and abs(value) <= 1e6 for value in bounds)
            or not (xmin < xmax and ymin < ymax)):
        raise ValueError('轴行程限位须为有限数值，且各轴下限小于上限。')
    return bounds


def settings_path():
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'IFOV' / 'console_startup.json'


def validate_settings(mode, netid, port, area, axis_limits=None):
    if mode not in ('演示（无硬件连接）', '真实 ADS'):
        raise ValueError('请选择连接模式')
    netid = netid.strip()
    if netid:
        parts = netid.split('.')
        if len(parts) != 6 or not all(part.isascii() and part.isdecimal() and int(part) <= 255 for part in parts):
            raise ValueError('AMS Net ID 须包含六段 0–255 的数字，连接本机时可留空')
    port = int(port)
    if not 1 <= port <= 65535:
        raise ValueError('ADS 端口须为 1–65535')
    return dict(mode=mode, netid=netid, port=port,
                area=validate_area(area) if area and any(str(value).strip() for value in area) else None,
                axis_limits=validate_axis_limits(axis_limits) if axis_limits and any(str(value).strip() for value in axis_limits) else None)


def load_settings(path):
    try:
        with path.open(encoding='utf-8') as stream:
            data = json.load(stream)
    except FileNotFoundError:
        return None
    return validate_settings(data['mode'], data['netid'], data['port'], data['area'], data.get('axis_limits'))


def save_settings(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
            staged = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2)
        staged.replace(path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)

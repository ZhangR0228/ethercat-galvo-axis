"""Workpiece coordinates and portable field settings; no hardware writes here.

The PLC owns the live origin. Importing a profile only fills the field form and
never restores an old origin, a machine reference, calibration, or motion.
"""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path

ANCHORS=('左边中点','左下角','中心','自定义边界')
TOLERANCE=0.001


def number(value):
    value=float(value)
    if not math.isfinite(value) or abs(value)>1e6:
        raise ValueError('坐标必须为有限数值，绝对值不超过 1e6 mm')
    return value


@dataclass(frozen=True)
class Field:
    xmin: float
    ymin: float
    xmax: float
    ymax: float

    def __post_init__(self):
        for name in ('xmin','ymin','xmax','ymax'):
            object.__setattr__(self,name,number(getattr(self,name)))
        if self.xmax<=self.xmin or self.ymax<=self.ymin:
            raise ValueError('幅面宽度和高度必须大于 0')

    @classmethod
    def from_size(cls,width,height,anchor=ANCHORS[0]):
        width=number(width);height=number(height)
        if width<=0 or height<=0:raise ValueError('幅面宽度和高度必须大于 0')
        if anchor==ANCHORS[0]:return cls(0,-height/2,width,height/2)
        if anchor==ANCHORS[1]:return cls(0,0,width,height)
        if anchor==ANCHORS[2]:return cls(-width/2,-height/2,width/2,height/2)
        raise ValueError('请选择幅面原点位置，或填写自定义边界')

    @classmethod
    def from_corner(cls,x,y):
        x=number(x);y=number(y)
        return cls(min(0,x),min(0,y),max(0,x),max(0,y))

    def contains(self,x,y):
        x=number(x);y=number(y)
        return self.xmin-TOLERANCE<=x<=self.xmax+TOLERANCE and self.ymin-TOLERANCE<=y<=self.ymax+TOLERANCE

    def request_values(self):
        return dict(lrWorkXMin=self.xmin,lrWorkYMin=self.ymin,lrWorkXMax=self.xmax,lrWorkYMax=self.ymax)


def work_point(axis,galvo_x,galvo_y,axis_origin,galvo_origin_x,galvo_origin_y,directions=(1,1,1)):
    """Signs refer to beam displacement relative to the workpiece."""
    a,x,y=directions
    return (a*(axis-axis_origin)+x*(galvo_x-galvo_origin_x),y*(galvo_y-galvo_origin_y))


def save_profile(path,field,anchor,origin_record=None,target=None):
    record=dict(format='IFOV_WORKSPACE',version=1,
        saved_at=datetime.now(timezone.utc).isoformat(),field_mm=asdict(field),
        anchor=anchor,origin_record=origin_record,target=target,
        origin_restore_allowed=False)
    Path(path).write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')


def load_profile(path):
    source=Path(path)
    if source.stat().st_size>65536:raise ValueError('幅面配置文件过大')
    record=json.loads(source.read_text(encoding='utf-8-sig'))
    if not isinstance(record,dict) or record.get('format')!='IFOV_WORKSPACE' or record.get('version')!=1:
        raise ValueError('不是受支持的 IFOV 幅面配置文件')
    values=record.get('field_mm')
    if not isinstance(values,dict) or set(values)!={'xmin','ymin','xmax','ymax'}:
        raise ValueError('幅面配置缺少有效边界')
    # Origins are deliberately informational, including when this is an ADS file
    # opened in demonstration mode or when the machine has been powered off.
    return Field(**values),record

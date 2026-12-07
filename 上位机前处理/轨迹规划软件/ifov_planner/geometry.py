"""SVG centerline geometry. Arc conversion follows SVG 2 Appendix B.

https://www.w3.org/TR/SVG/implnote.html#ArcImplementationNotes
SVG is data only: scripts, images, CSS and unexpanded clipping are rejected.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import numpy as np

NUMBER = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")
EPS = 1e-12


class SvgError(ValueError):
    pass


class Scanner:
    def __init__(self, text):
        self.text, self.i = text, 0

    def peek(self):
        while self.i < len(self.text) and self.text[self.i] in " \r\n\t,":
            self.i += 1
        return self.text[self.i:self.i + 1]

    def number(self):
        self.peek()
        m = NUMBER.match(self.text, self.i)
        if not m:
            raise SvgError(f"SVG 路径在字符 {self.i} 处缺少数字")
        self.i = m.end()
        result = float(m.group())
        if not math.isfinite(result) or abs(result) > 1e12:
            raise SvgError("SVG 坐标超出可处理范围")
        return result

    def flag(self):
        if self.peek() not in ("0", "1"):
            raise SvgError("圆弧的 large-arc / sweep 标志必须为 0 或 1")
        value = int(self.text[self.i])
        self.i += 1
        return value

    def pair(self):
        return complex(self.number(), self.number())


@dataclass
class Segment:
    kind: str
    points: tuple[complex, ...]
    arc: tuple | None = None
    matrix: np.ndarray = field(default_factory=lambda: np.eye(3))

    def values(self, u):
        """Position, first and second parameter derivatives, after transforms."""
        u = np.atleast_1d(np.asarray(u, dtype=float))
        p = self.points
        if self.kind == "L":
            z = p[0] + u * (p[1] - p[0])
            dz = np.full(u.shape, p[1] - p[0], dtype=complex)
            ddz = np.zeros(u.shape, dtype=complex)
        elif self.kind == "Q":
            z = (1-u)**2*p[0] + 2*(1-u)*u*p[1] + u**2*p[2]
            dz = 2*((1-u)*(p[1]-p[0]) + u*(p[2]-p[1]))
            ddz = np.full(u.shape, 2*(p[2]-2*p[1]+p[0]), dtype=complex)
        elif self.kind == "C":
            z = (1-u)**3*p[0] + 3*(1-u)**2*u*p[1] + 3*(1-u)*u**2*p[2] + u**3*p[3]
            dz = 3*((1-u)**2*(p[1]-p[0]) + 2*(1-u)*u*(p[2]-p[1]) + u**2*(p[3]-p[2]))
            ddz = 6*((1-u)*(p[2]-2*p[1]+p[0]) + u*(p[3]-2*p[2]+p[1]))
        else:
            center, rx, ry, phi, theta, delta = self.arc
            angle = theta + delta*u
            rotation = complex(math.cos(phi), math.sin(phi))
            z = center + (rx*np.cos(angle) + 1j*ry*np.sin(angle))*rotation
            dz = (-rx*np.sin(angle) + 1j*ry*np.cos(angle))*rotation*delta
            ddz = (-rx*np.cos(angle) - 1j*ry*np.sin(angle))*rotation*delta**2
        def xy(v):
            return np.column_stack((v.real, v.imag)) @ self.matrix[:2, :2].T
        return xy(z) + self.matrix[:2, 2], xy(dz), xy(ddz)

    def point(self, u):
        return self.values([u])[0][0]

    def tangent(self, u):
        d = self.values([u])[1][0]
        if np.linalg.norm(d) < EPS:
            # Endpoint control handles may coincide; use the one-sided tangent.
            d = self.values([min(1-1e-7, max(1e-7, u))])[1][0]
        norm = np.linalg.norm(d)
        if norm < EPS:
            raise SvgError("路径包含无法确定切线的退化曲线，请先清理该路径")
        return d / norm

    def curvature(self, u):
        _, d, dd = self.values(u)
        norm = np.linalg.norm(d, axis=1)
        return np.divide(np.abs(d[:, 0]*dd[:, 1]-d[:, 1]*dd[:, 0]),
                         norm**3, out=np.zeros_like(norm), where=norm > EPS)

    def transformed(self, matrix):
        return Segment(self.kind, self.points, self.arc, matrix @ self.matrix)

    def bounds(self):
        us = [0., 1.]
        if self.kind in ("Q", "C"):
            p = np.array([[v.real, v.imag] for v in self.points]) @ self.matrix[:2, :2].T
            for axis in range(2):
                q = p[:, axis]
                coefficients = ([q[0]-2*q[1]+q[2], q[1]-q[0]] if self.kind == "Q"
                                else [-q[0]+3*q[1]-3*q[2]+q[3], 2*(q[0]-2*q[1]+q[2]), q[1]-q[0]])
                for r in np.roots(np.trim_zeros(coefficients, "f")):
                    if abs(r.imag) < 1e-9 and 0 < r.real < 1:
                        us.append(float(r.real))
        elif self.kind == "A":
            _, rx, ry, phi, start, delta = self.arc
            a = self.matrix[:2, :2] @ np.array([rx*math.cos(phi), rx*math.sin(phi)])
            b = self.matrix[:2, :2] @ np.array([-ry*math.sin(phi), ry*math.cos(phi)])
            for axis in range(2):
                angle = math.atan2(b[axis], a[axis])
                for k in range(-4, 5):
                    u = (angle + k*math.pi - start)/delta
                    if 0 < u < 1:
                        us.append(u)
        xy = self.values(us)[0]
        return np.min(xy, axis=0), np.max(xy, axis=0)

    def lookup(self, tolerance, max_step=0.35):
        """Adaptive parameter / chord-length table, with bounded chord error."""
        result = [0.]
        def split(a, b, depth):
            uv = np.linspace(a, b, 5)
            xy = self.values(uv)[0]
            chord = xy[-1]-xy[0]
            length2 = float(chord @ chord)
            if length2 > EPS**2:
                alpha = np.clip((xy[1:-1]-xy[0]) @ chord / length2, 0, 1)
                error = np.max(np.linalg.norm(xy[1:-1]-xy[0]-alpha[:, None]*chord, axis=1))
            else:
                error = np.max(np.linalg.norm(xy[1:-1]-xy[0], axis=1))
            poly_length = np.sum(np.linalg.norm(np.diff(xy, axis=0), axis=1))
            if error > tolerance/2 or poly_length > max_step or (self.kind != "L" and depth < 3):
                if depth >= 24 or len(result) > 200000:
                    raise SvgError("曲线过于复杂，或轮廓误差设置过小")
                mid = (a+b)/2
                split(a, mid, depth+1)
                split(mid, b, depth+1)
            else:
                result.append(b)
        split(0., 1., 0)
        u = np.array(result)
        s = self.arc_lengths(u)
        keep = np.r_[True, np.diff(s) > EPS]
        return u[keep], s[keep]

    def arc_lengths(self, u):
        # Integrate |dP/du| rather than chord lengths: this also makes the
        # inverse arc-length interpolation smooth across table boundaries.
        nodes, weights = np.polynomial.legendre.leggauss(5)
        mid, half = (u[:-1]+u[1:])/2, np.diff(u)/2
        samples = mid[:, None]+half[:, None]*nodes
        derivative = self.values(samples.ravel())[1].reshape(len(mid), 5, 2)
        lengths = (np.linalg.norm(derivative, axis=2) @ weights)*half
        return np.r_[0., np.cumsum(lengths)]


def arc_segment(start, end, rx, ry, degrees, large, sweep, matrix):
    rx, ry = abs(rx), abs(ry)
    if abs(end-start) < EPS:
        return None
    if rx < EPS or ry < EPS:
        return Segment("L", (start, end), matrix=matrix)
    phi = math.radians(degrees % 360)
    rotation = complex(math.cos(phi), math.sin(phi))
    q = (start-end)/2/rotation
    factor = q.real**2/rx**2 + q.imag**2/ry**2
    if factor > 1:
        rx *= math.sqrt(factor)
        ry *= math.sqrt(factor)
    denominator = rx**2*q.imag**2 + ry**2*q.real**2
    coefficient = math.sqrt(max(0., (rx**2*ry**2-denominator)/denominator))
    if large == sweep:
        coefficient = -coefficient
    c = coefficient*complex(rx*q.imag/ry, -ry*q.real/rx)
    center = (start+end)/2 + c*rotation
    a = complex((q.real-c.real)/rx, (q.imag-c.imag)/ry)
    b = complex((-q.real-c.real)/rx, (-q.imag-c.imag)/ry)
    theta = math.atan2(a.imag, a.real)
    delta = math.atan2((a.conjugate()*b).imag, (a.conjugate()*b).real)
    if sweep and delta < 0:
        delta += 2*math.pi
    elif not sweep and delta > 0:
        delta -= 2*math.pi
    return Segment("A", (start, end), (center, rx, ry, phi, theta, delta), matrix)


def parse_path(text, matrix=None):
    scan = Scanner(text)
    matrix = np.eye(3) if matrix is None else matrix
    paths, current_path = [], []
    current = start = 0j
    command, previous, control = None, None, None
    has_move = False
    def flush():
        nonlocal current_path
        if current_path:
            paths.append(current_path)
        current_path = []
    while scan.peek():
        token = scan.peek()
        if token.isalpha():
            command = token
            scan.i += 1
        elif command is None:
            raise SvgError("SVG 路径缺少命令")
        kind = command.upper()
        relative = command.islower()
        origin = current if relative else 0j
        if kind not in "MLHVCSQTAZ":
            raise SvgError(f"暂不支持 SVG 路径命令 {command}")
        if kind != "M" and not has_move:
            raise SvgError("SVG 路径必须以 M 开始")
        if kind == "M":
            point = scan.pair()+origin
            flush()
            current = start = point
            has_move = True
            command = "l" if relative else "L"
        elif kind == "Z":
            if abs(current-start) > EPS:
                current_path.append(Segment("L", (current, start), matrix=matrix))
            current = start
            flush()
            command = None
        elif kind in "LHV":
            point = (scan.pair()+origin if kind == "L" else
                     complex(scan.number()+(current.real if relative else 0), current.imag) if kind == "H" else
                     complex(current.real, scan.number()+(current.imag if relative else 0)))
            if abs(point-current) > EPS:
                current_path.append(Segment("L", (current, point), matrix=matrix))
            current = point
        elif kind in "CS":
            c1 = (scan.pair()+origin if kind == "C" else
                  2*current-control if previous in ("C", "S") else current)
            c2, point = scan.pair()+origin, scan.pair()+origin
            current_path.append(Segment("C", (current, c1, c2, point), matrix=matrix))
            current, control = point, c2
        elif kind in "QT":
            c1 = (scan.pair()+origin if kind == "Q" else
                  2*current-control if previous in ("Q", "T") else current)
            point = scan.pair()+origin
            current_path.append(Segment("Q", (current, c1, point), matrix=matrix))
            current, control = point, c1
        else:
            rx, ry, degrees = scan.number(), scan.number(), scan.number()
            large, sweep = scan.flag(), scan.flag()
            point = scan.pair()+origin
            segment = arc_segment(current, point, rx, ry, degrees, large, sweep, matrix)
            if segment:
                current_path.append(segment)
            current = point
        previous = kind
        if sum(map(len, paths))+len(current_path) > 50000:
            raise SvgError("SVG 超过 50000 个几何段，请简化后导入")
    flush()
    return paths


def transform_matrix(text):
    result = np.eye(3)
    cursor = 0
    for match in re.finditer(r"([A-Za-z]+)\s*\(([^)]*)\)", text or ""):
        if text[cursor:match.start()].strip(" ,\t\r\n"):
            raise SvgError("SVG transform 格式错误")
        cursor = match.end()
        scan, values = Scanner(match[2]), []
        while scan.peek():
            values.append(scan.number())
        name = match[1]
        m = np.eye(3)
        if name == "matrix" and len(values) == 6:
            a, b, c, d, e, f = values
            m = np.array([[a, c, e], [b, d, f], [0, 0, 1.]])
        elif name == "translate" and len(values) in (1, 2):
            m[:2, 2] = [values[0], values[1] if len(values) == 2 else 0]
        elif name == "scale" and len(values) in (1, 2):
            m[0, 0], m[1, 1] = values[0], values[-1]
        elif name == "rotate" and len(values) in (1, 3):
            angle = math.radians(values[0])
            m[:2, :2] = [[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]]
            if len(values) == 3:
                center = np.array(values[1:])
                m[:2, 2] = center-m[:2, :2]@center
        elif name in ("skewX", "skewY") and len(values) == 1:
            m[0 if name == "skewX" else 1, 1 if name == "skewX" else 0] = math.tan(math.radians(values[0]))
        else:
            raise SvgError(f"不支持的 transform：{name}")
        result = result @ m
    if (text or "")[cursor:].strip(" ,\t\r\n"):
        raise SvgError("SVG transform 格式错误")
    return result


@dataclass
class Drawing:
    paths: list[list[Segment]]
    source: Path
    notes: list[str]

    def bounds(self):
        bounds = [s.bounds() for path in self.paths for s in path]
        return np.min([b[0] for b in bounds], axis=0), np.max([b[1] for b in bounds], axis=0)

    def scaled(self, width_mm, flip_y=True, offset_x=0., offset_y=0.):
        lo, hi = self.bounds()
        if hi[0]-lo[0] < EPS:
            raise SvgError("轨迹横向跨度为零，不能按加工宽度缩放")
        scale = width_mm/(hi[0]-lo[0])
        sy = -scale if flip_y else scale
        matrix = np.array([[scale, 0, offset_x-lo[0]*scale],
                           [0, sy, offset_y-(lo[1]+hi[1])*sy/2], [0, 0, 1.]])
        return Drawing([[s.transformed(matrix) for s in path] for path in self.paths], self.source, self.notes.copy())


def load_svg(path: Path):
    path = Path(path)
    if path.stat().st_size > 8_000_000:
        raise SvgError("SVG 文件大于 8 MB，请先简化")
    data = path.read_bytes()
    if re.search(br"<!\s*(DOCTYPE|ENTITY)", data, re.I):
        raise SvgError("请导出不含 DTD / ENTITY 的普通 SVG")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise SvgError(f"SVG XML 格式错误：{exc}") from exc
    if root.tag.split("}")[-1] != "svg":
        raise SvgError("文件不是 SVG")
    # A stylesheet in <defs> still affects visible shapes outside that block.
    # Reject global styling even though the definitions themselves are skipped.
    if any(e.tag.split("}")[-1] in {"style", "script"} for e in root.iter()):
        raise SvgError("暂不支持样式表或脚本，请导出普通 SVG 路径")
    ids = {e.get("id"): e for e in root.iter() if e.get("id")}
    paths, notes = [], []
    def length(e, key, default="0"):
        value = e.get(key, default)
        m = re.fullmatch(r"\s*("+NUMBER.pattern+r")(?:px)?\s*", value)
        if not m:
            raise SvgError(f"{key} 使用了不支持的单位，请先将图形转换为普通路径")
        return float(m[1])
    def walk(e, matrix, inherited, stack=()):
        tag = e.tag.split("}")[-1]
        if tag in {"defs", "metadata", "title", "desc", "namedview", "guide"}:
            return
        if tag in {"script", "image", "foreignObject", "text", "style", "animate", "animateMotion", "set"}:
            raise SvgError(f"不支持 <{tag}>，请先将可见图形转换为普通矢量路径")
        style = inherited.copy()
        style.update({k: v for k, v in e.attrib.items() if k in {"fill", "stroke", "display", "visibility", "opacity", "clip-path", "mask", "filter"}})
        for item in e.get("style", "").split(";"):
            if ":" in item:
                k, v = item.split(":", 1)
                style[k.strip()] = v.strip()
        if style.get("display") == "none" or style.get("visibility") in {"hidden", "collapse"} or style.get("opacity") == "0":
            return
        if e.get("class") or "transform" in style:
            raise SvgError("暂不支持 CSS class / CSS transform，请导出普通 SVG 路径")
        for key in ("clip-path", "mask", "filter"):
            if style.get(key, "none") != "none":
                raise SvgError(f"暂不支持 {key}，请先将效果转换为实际路径")
        matrix = matrix @ transform_matrix(e.get("transform", ""))
        if tag == "use":
            href = e.get("href", e.get("{http://www.w3.org/1999/xlink}href", ""))
            if not href.startswith("#") or href[1:] not in ids or href in stack or len(stack) >= 16:
                raise SvgError("use 引用无效、引用外部文件或存在循环")
            shift = np.eye(3)
            shift[:2, 2] = [length(e, "x"), length(e, "y")]
            walk(ids[href[1:]], matrix @ shift, style, stack+(href,))
            return
        if tag in {"svg", "g", "a"}:
            if tag == "svg" and e is not root:
                raise SvgError("暂不支持嵌套 SVG 视口，请展开为普通路径")
            for child in e:
                walk(child, matrix, style, stack)
            return
        if tag == "path":
            text = e.get("d", "")
        elif tag == "line":
            text = f"M{length(e, 'x1')} {length(e, 'y1')} L{length(e, 'x2')} {length(e, 'y2')}"
        elif tag in {"polyline", "polygon"}:
            scan, pts = Scanner(e.get("points", "")), []
            while scan.peek():
                pts.append(scan.pair())
            if len(pts) < 2:
                return
            text = "M"+" L".join(f"{p.real} {p.imag}" for p in pts)+( " Z" if tag == "polygon" else "")
        elif tag == "rect":
            if length(e, "rx") or length(e, "ry"):
                raise SvgError("请将圆角矩形转换为路径后导入")
            x, y, w, h = (length(e, k) for k in ("x", "y", "width", "height"))
            if w < 0 or h < 0:
                raise SvgError("矩形尺寸无效")
            text = f"M{x} {y} h{w} v{h} h{-w} Z"
        elif tag in {"circle", "ellipse"}:
            x, y = length(e, "cx"), length(e, "cy")
            rx = length(e, "r" if tag == "circle" else "rx")
            ry = rx if tag == "circle" else length(e, "ry")
            if rx <= 0 or ry <= 0:
                return
            text = f"M{x+rx} {y} A{rx} {ry} 0 0 1 {x} {y+ry} A{rx} {ry} 0 0 1 {x-rx} {y} A{rx} {ry} 0 0 1 {x} {y-ry} A{rx} {ry} 0 0 1 {x+rx} {y} Z"
        else:
            raise SvgError(f"暂不支持 SVG 元素 <{tag}>")
        if style.get("fill", "black") == "none" and style.get("stroke", "none") == "none":
            return
        if style.get("fill", "black") != "none":
            note = "检测到填充图形：本软件仅沿矢量路径规划，不生成填充扫描线。"
            if note not in notes:
                notes.append(note)
        paths.extend(parse_path(text, matrix))
        if sum(map(len, paths)) > 50000:
            raise SvgError("SVG 几何段数过多，请简化")
    walk(root, np.eye(3), {})
    if not paths:
        raise SvgError("SVG 中没有可处理的可见矢量路径")
    drawing = Drawing(paths, path.resolve(), notes)
    lo, hi = drawing.bounds()
    if not np.all(np.isfinite([lo, hi])):
        raise SvgError("SVG 包含无效坐标")
    return drawing

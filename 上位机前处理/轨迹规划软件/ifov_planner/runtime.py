"""Separate bundled read-only resources from user-writable output paths.

PyInstaller one-file resources live in sys._MEIPASS and disappear on exit.
Output is deliberately anchored to the actual executable's directory instead.
"""
from dataclasses import dataclass
from pathlib import Path
import sys


@dataclass(frozen=True)
class RuntimePaths:
    frozen: bool
    software_root: Path
    resource_root: Path
    core: Path
    sample: Path
    icon: Path

    @property
    def output(self):
        return self.software_root/'输出结果'/'最新结果'


def resolve_paths():
    source_root = Path(__file__).resolve().parents[1]
    if getattr(sys, 'frozen', False):
        resources = Path(sys._MEIPASS)/'ifov_resources'
        return RuntimePaths(True, Path(sys.executable).resolve().parent, resources,
                            resources/'position_velocity_joint_mpc_split_demo.py',
                            resources/'07_纯线_折角圆弧测试.svg', resources/'app.ico')
    return RuntimePaths(False, source_root, source_root/'assets',
                        source_root.parent/'轨迹分解算法'/'源代码'/'position_velocity_joint_mpc_split_demo.py',
                        source_root.parent/'输入轨迹SVG图'/'07_纯线_折角圆弧测试.svg',
                        source_root/'assets'/'app.ico')


PATHS = resolve_paths()


def describe_runtime():
    """Diagnostics for portable-build validation; no machine/network probing."""
    import numpy
    import matplotlib
    import _tkinter
    import ctypes
    python_dll = ''
    if sys.platform == 'win32':
        buffer = ctypes.create_unicode_buffer(32768)
        ctypes.windll.kernel32.GetModuleFileNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint]
        ctypes.windll.kernel32.GetModuleFileNameW(ctypes.pythonapi._handle, buffer, len(buffer))
        python_dll = buffer.value
    return dict(frozen=PATHS.frozen, executable=str(Path(sys.executable).resolve()),
                bundle_root=str(getattr(sys, '_MEIPASS', '')),
                software_root=str(PATHS.software_root), default_output=str(PATHS.output),
                core_path=str(PATHS.core), sample_path=str(PATHS.sample),
                numpy_module=numpy.__file__, matplotlib_module=matplotlib.__file__,
                matplotlib_data=matplotlib.get_data_path(), tkinter_module=_tkinter.__file__,
                python_dll=python_dll, sys_path=list(sys.path))

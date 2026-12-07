"""Hidden-window self-check for the shipped executable, including Tk resources."""
import time
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

from .gui import Studio


def desktop_self_check(svg, output, settings):
    root = tk.Tk()
    root.withdraw()
    errors = []
    previous_error = messagebox.showerror
    messagebox.showerror = lambda title, message, **kwargs: errors.append(f'{title}: {message}')
    app = None
    try:
        app = Studio(root, svg, output, settings)
        root.update()
        if errors or app.raw is None:
            raise RuntimeError('; '.join(errors) or '内置示例未能导入')
        app.start()
        deadline = time.monotonic()+90
        while app.result is None and not errors and time.monotonic() < deadline:
            root.update()
            time.sleep(.02)
        if errors or app.result is None:
            raise RuntimeError('; '.join(errors) or '桌面后台计算超时或失败')
        root.update()
        if app.progress.get() != 100:
            raise RuntimeError('桌面进度未完成')
        app.jump_text.set('600')
        app.jump_to()
        if app.page != 600//app.PAGE_SIZE:
            raise RuntimeError('周期点分页检查失败')
        if not (Path(output)/'周期序列.csv').is_file():
            raise RuntimeError('桌面未生成周期序列')
        gui = dict(hidden_tk_created=True, svg_imported=True, background_computation=True,
                   export_verified=True, page_jump_verified=True,
                   tcl_library=root.tk.eval('info library'), tk_version=root.tk.call('package', 'provide', 'Tk'))
        return app.result, gui
    finally:
        messagebox.showerror = previous_error
        if app is not None and app.worker and app.worker.is_alive():
            app.cancel.set()
            app.worker.join(timeout=15)
        root.destroy()

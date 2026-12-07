from pathlib import Path
import argparse,json,os,sys,traceback

BASE=Path(__file__).resolve().parent
def main():
    parser=argparse.ArgumentParser(description='IFOV 设备控制台')
    parser.add_argument('--self-test',action='store_true');parser.add_argument('--ui-test',action='store_true');parser.add_argument('--output',type=Path)
    parser.add_argument('--online',action='store_true',help='启动并连接本机 PLC 的真实 ADS 接口')
    args=parser.parse_args()
    if args.online and (args.self_test or args.ui_test):
        parser.error('--online 不能与离线测试模式同时使用')
    def mark(text):
        if args.output and args.ui_test:
            with args.output.with_suffix('.startup.log').open('a',encoding='utf-8') as stream:stream.write(text+'\n')
    mark('parsed arguments')
    if args.self_test:
        from ifov_console.selftest import run
        result=run()
        svg=os.environ.get('IFOV_SELF_TEST_SVG')
        if svg:
            from ifov_console.job_format import Job
            from ifov_console.planner import plan_svg
            job=Job.unpack(plan_svg(svg,112).pack())
            result['svg_planning']=dict(points=len(job.points),cycle_us=job.cycle_us)
        text=json.dumps(result,ensure_ascii=False,indent=2)
        if args.output:args.output.write_text(text,encoding='utf-8')
        elif sys.stdout:print(text)
        return 0 if result['successful'] else 1
    import tkinter as tk
    mark('imported tkinter')
    from ifov_console.app import ConsoleApp
    mark('imported application')
    root=tk.Tk()
    mark('created Tk root')
    if args.ui_test:
        root.withdraw()
        def callback_error(kind,value,tb):
            result=dict(successful=False,error=''.join(traceback.format_exception(kind,value,tb)),hardware_accessed=False)
            if args.output:args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            root.destroy()
        root.report_callback_exception=callback_error
    app=ConsoleApp(root)
    mark('constructed application')
    if not args.ui_test:
        app.restore_settings()
    if args.online:
        app.mode.set('真实 ADS')
        root.after(200,app.connect)
    elif not args.ui_test:
        root.after_idle(app.open_settings)
    if args.ui_test:
        from ifov_console.selftest import install_ui_test
        root.withdraw();install_ui_test(root,app,args.output);mark('installed UI test')
    root.mainloop()
    return 0


if __name__=='__main__':
    try:code=main()
    except Exception:
        error=traceback.format_exc()
        if '--output' in sys.argv:
            path=Path(sys.argv[sys.argv.index('--output')+1])
            path.write_text(json.dumps(dict(successful=False,error=error,hardware_accessed=False),ensure_ascii=False,indent=2),encoding='utf-8')
        elif sys.stderr:sys.stderr.write(error)
        code=1
    raise SystemExit(code)

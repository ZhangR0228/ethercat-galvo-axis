"""Package the console using the existing isolated Windows build environment."""
from pathlib import Path
import hashlib,json,os,subprocess,sys

BASE=Path(__file__).resolve().parents[1];ROOT=BASE.parents[1]
CORE=BASE.parent/'TwinCAT轨迹播放器'
PY=ROOT/'agent'/'build'/'trajectory-exe-venv'/'Scripts'/'python.exe'
WORK=ROOT/'agent'/'build'/'ifov-console-exe'
DIST=BASE/'发布'


def main():
    for path in (WORK,DIST,WORK/'cache',WORK/'work'):
        assert path.resolve().is_relative_to(ROOT.resolve());path.mkdir(parents=True,exist_ok=True)
    spec=WORK/'console.spec'
    icon=ROOT/'上位机前处理'/'轨迹规划软件'/'assets'/'app.ico'
    spec.write_text(f'''a=Analysis([{str(BASE/'console.py')!r}],pathex=[{str(BASE)!r}],
binaries=[],datas=[],hiddenimports=[],hookspath=[],hooksconfig={{}},runtime_hooks=[],
excludes=['numpy','matplotlib','PySide6','PyQt6','pytest','IPython'],noarchive=False,optimize=0)
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,a.binaries,a.datas,[],name='IFOV设备控制台',debug=False,
bootloader_ignore_signals=False,strip=False,upx=False,console=False,
disable_windowed_traceback=False,icon={str(icon)!r},uac_admin=False)
''',encoding='utf-8')
    env=os.environ.copy();env['PYINSTALLER_CONFIG_DIR']=str(WORK/'cache');env['PYTHONUTF8']='1'
    with (WORK/'build.log').open('w',encoding='utf-8') as log:
        proc=subprocess.run([str(PY),'-m','PyInstaller','--noconfirm','--clean','--distpath',str(DIST),'--workpath',str(WORK/'work'),str(spec)],cwd=BASE,env=env,stdout=log,stderr=subprocess.STDOUT)
    if proc.returncode:
        print((WORK/'build.log').read_text(encoding='utf-8')[-6000:]);raise SystemExit(proc.returncode)
    exe=DIST/'IFOV设备控制台.exe';assert exe.exists()
    checks={}
    for kind in ('self-test','ui-test'):
        output=WORK/(kind+'.json')
        if output.exists():output.unlink()
        proc=subprocess.run([str(exe),'--'+kind,'--output',str(output)],cwd=BASE,timeout=60)
        assert proc.returncode==0 and output.exists(),kind
        checks[kind]=json.loads(output.read_text(encoding='utf-8'));assert checks[kind]['successful'],checks[kind]
    native=json.loads((BASE/'native_validation'/'verified.json').read_text(encoding='utf-8'))
    for name,digest in native['source_sha256'].items():
        assert hashlib.sha256((BASE/name).read_bytes()).hexdigest()==digest,'PLC source differs from native build: '+name
    result=dict(version='1.2.0',date='2026-11-19',file=exe.name,bytes=exe.stat().st_size,sha256=hashlib.sha256(exe.read_bytes()).hexdigest(),
        platform='Windows x64',onefile=True,python_required=False,twincat_ads_installation_required_for_live_connection=True,
        native_plc_compiled=native['native_compiled'],plc_runtime_executed=False,hardware_activated=False,checks=checks,
        source_sha256={p.relative_to(BASE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in [BASE/'console.py',*sorted((BASE/'ifov_console').glob('*.py'))]})
    (DIST/'build_manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(exe=str(exe),bytes=result['bytes'],sha256=result['sha256'],checks_passed=True),ensure_ascii=False))


if __name__=='__main__':main()

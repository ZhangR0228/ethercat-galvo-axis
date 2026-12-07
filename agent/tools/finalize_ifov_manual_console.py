"""Finish release metadata after the built EXE passed normal-desktop UI checks."""
from pathlib import Path
import ctypes as C
import hashlib
import json
import shutil
import sys

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'主站'/'IFOV控制台'
WORK=ROOT/'agent'/'build'/'ifov-console-exe'
RUN=ROOT/'agent'/'build'/'ifov_live_laser_20261117'
sys.path.insert(0,str(BASE))
from ifov_console.protocol import Request,Status,VERSION
from ifov_console import __version__

sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
exe=BASE/'发布'/'IFOV设备控制台.exe'
assert __version__=='1.1.0' and VERSION==2
assert C.sizeof(Request)==328 and C.sizeof(Status)==152
checks={}
for kind,path in [('self-test',WORK/'self-test.json'),('ui-test',RUN/'normal_ui_test.json')]:
    assert path.stat().st_mtime>=exe.stat().st_mtime,(kind,'stale result')
    result=json.loads(path.read_text(encoding='utf-8'))
    assert result['successful'] and not result['hardware_accessed'],result
    checks[kind]=result
assert checks['self-test']['request_bytes']==328 and checks['self-test']['status_bytes']==152
assert checks['ui-test']['laser_timed_button_workflow']
sources=[BASE/'console.py',*sorted((BASE/'ifov_console').glob('*.py'))]
for source in sources:assert source.stat().st_mtime<=exe.stat().st_mtime,source
build_log=(WORK/'build.log').read_text(encoding='utf-8')
assert 'completed successfully' in build_log
native=json.loads((BASE/'native_validation'/'verified.json').read_text(encoding='utf-8'))
assert native['native_compiled'] and native['last_build_info']==0
for path,digest in native['source_sha256'].items():assert sha(BASE/path)==digest,path
result=dict(version='1.1.0',date='2026-11-18',file=exe.name,bytes=exe.stat().st_size,sha256=sha(exe),
    platform='Windows x64',onefile=True,python_required=False,
    twincat_ads_installation_required_for_live_connection=True,
    native_plc_compiled=True,plc_runtime_executed=False,hardware_activated=False,
    checks=checks,ui_verification_environment='normal Windows desktop; demonstration transport only',
    source_sha256={p.relative_to(BASE).as_posix():sha(p) for p in sources})
(BASE/'发布'/'build_manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copy2(RUN/'runtime_probe.json',BASE/'native_validation'/'runtime_probe.json')
shutil.copy2(RUN/'normal_ui_test.json',WORK/'ui-test.json')
for name in ('README.txt','开始使用.txt'):
    path=BASE/name;text=path.read_text(encoding='utf-8')
    text=text.replace('当前版本 1.1.0 / 2026-11-17','当前版本 1.1.0 / 2026-11-18')
    text=text.replace('日期 2026-11-17','日期 2026-11-18')
    path.write_text(text,encoding='utf-8')
path=BASE/'tools'/'validate_release.py'
text=path.read_text(encoding='utf-8').replace('2026-11-17','2026-11-18')
path.write_text(text,encoding='utf-8')
print(json.dumps(dict(exe=str(exe),version=__version__,sha256=result['sha256'],packaged_checks_passed=True,hardware_activated=False),ensure_ascii=False))

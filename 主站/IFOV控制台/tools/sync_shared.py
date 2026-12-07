"""Keep the job converter and scalar ST test harness byte-identical to the core."""
from pathlib import Path
import hashlib,json,shutil
BASE=Path(__file__).resolve().parents[1]
CORE=BASE.parent/'TwinCAT轨迹播放器'
files=[(CORE/'tools'/'job_format.py',BASE/'ifov_console'/'job_format.py'),
       (CORE/'tests'/'st_runner.py',BASE/'tests'/'st_runner.py')]
records={}
for source,target in files:
    shutil.copy2(source,target)
    records[target.relative_to(BASE).as_posix()]=dict(source=source.relative_to(CORE).as_posix(),sha256=hashlib.sha256(target.read_bytes()).hexdigest())
(BASE/'shared_sources.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
print('Shared converter and scalar ST runner copied without changes.')

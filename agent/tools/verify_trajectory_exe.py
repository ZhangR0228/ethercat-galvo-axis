"""Verify the delivered EXE from an isolated directory with Python removed from PATH."""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
from html import escape
import json
import os
from pathlib import Path
import shutil
import re
import subprocess
import sys
import time
import uuid

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT/'上位机前处理'/'轨迹规划软件'
DEST = APP/'发布'
CACHE = ROOT/'agent'/'tmp'/'trajectory_exe_validation'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def attach_release_summary(report_path=None):
    """Append binary validation without rewriting the earlier source test record."""
    report_path = Path(report_path or APP/'验收报告.html')
    manifest_file, validation_file = DEST/'build_manifest.json', DEST/'打包验证.json'
    if not all(p.is_file() for p in (report_path, manifest_file, validation_file)):
        return False
    manifest = json.loads(manifest_file.read_text(encoding='utf-8'))
    validation = json.loads(validation_file.read_text(encoding='utf-8'))
    exe = DEST/manifest['file']
    if (manifest.get('validation_status') != 'passed' or validation.get('status') != 'passed'
            or not exe.is_file() or digest(exe) != validation['exe_sha256']):
        return False
    prefix = Path(os.path.relpath(DEST, report_path.parent)).as_posix()
    version = escape(manifest['software_version'])
    rows = ''
    titles = {'portable_default_cli': '独立目录默认计算', 'desktop_external_svg': '外部 SVG 桌面计算 / 导出 / 分页',
              'invalid_svg_rejected': '不支持的 SVG 拒绝与错误记录'}
    for scenario in validation['scenarios']:
        metrics = scenario['summary'].get('metrics')
        detail = (f"{metrics['samples']:,} 点 / {metrics['duration_s']:.3f} s" if metrics else '按预期拒绝；没有发布错误结果')
        rows += f"<tr><td>{titles.get(scenario['name'], escape(scenario['name']))}</td><td>{detail}</td><td><span class=\"badge pass\">通过</span></td></tr>"
    section = f'''<section id="exe-release-validation"><h2>EXE 发布补充验证 · v{version}</h2>
<p>验证日期：{escape(validation['validation_date'])}。本节补充单文件 EXE 的独立运行验证；原报告的基础软件测试记录保留。</p>
<p><strong>{validation['passed']} / {validation['check_count']} 项打包检查通过</strong> · Windows x64 · 单文件 · {manifest['bytes']/1024/1024:.2f} MiB · 无需另外安装 Python。</p>
<div class="table-wrap"><table><thead><tr><th>验证场景</th><th>结果摘要</th><th>判定</th></tr></thead><tbody>{rows}</tbody></table></div>
<p>将 EXE 单独复制到含中文和空格的目录，从空工作目录运行；PATH 中排除 Python，PYTHONHOME/PYTHONPATH 指向不存在的位置。已检查 Python DLL、NumPy、Matplotlib、Tcl/Tk、算法及示例均从包内加载；默认结果保存在 EXE 同级目录。</p>
<p class="section-note">这是本机隔离目录验证，未使用全新 Windows 虚拟机；没有进行 EtherCAT 回放或真实出光。</p>
<p><a href="{prefix}/{escape(manifest['file'], quote=True)}">打开 EXE</a> · <a href="{prefix}/使用说明.txt">EXE 使用说明</a> · <a href="{prefix}/打包验证.json">打包验证证据</a> · <a href="{prefix}/build_manifest.json">构建信息与校验值</a></p>
<p class="source-meta">EXE SHA-256：<code>{manifest['sha256']}</code></p></section>'''
    content = report_path.read_text(encoding='utf-8')
    if '<section id="exe-release-validation">' in content:
        content = re.sub(r'<section id="exe-release-validation">.*?</section>', lambda _: section, content, flags=re.S)
    else:
        content = content.replace('<section id="pending">', section+'<section id="pending">')
    content = content.replace('<td>独立 EXE 交付</td><td><span class="badge neutral">当前未提供</span></td><td>当前为依赖 Python 环境的可双击启动桌面版。</td>',
        f'<td>独立 EXE 交付</td><td><span class="badge pass">已提供</span></td><td>v{version} 单文件 Windows x64 EXE；独立运行验证通过，见上方补充记录。</td>')
    content = content.replace('当前代码文件的 SHA-256 快照', '基础软件验收时的代码 SHA-256 快照')
    pattern = r'(<script type="application/json" id="acceptance-evidence">)(.*?)(</script>)'
    match = re.search(pattern, content, re.S)
    if match:
        evidence = json.loads(match[2])
        evidence['exe_release_validation'] = dict(manifest=manifest, validation=validation)
        encoded = json.dumps(evidence, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
        content = content[:match.start(2)]+encoded+content[match.end(2):]
    report_path.write_text(content, encoding='utf-8')
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--validation-date', required=True)
    args = parser.parse_args()
    date.fromisoformat(args.validation_date)
    manifest_path = DEST/'build_manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    source_exe = DEST/manifest['file']
    assert digest(source_exe) == manifest['sha256'], 'EXE differs from build manifest'
    for name, expected in manifest['source_hashes'].items():
        assert digest(ROOT/name) == expected, f'Source changed after building: {name}'
    work = CACHE/('portable_'+uuid.uuid4().hex[:10])
    isolated = work/'独立运行 空格目录'
    isolated.mkdir(parents=True)
    cwd = work/'empty_working_directory'
    cwd.mkdir()
    exe = isolated/source_exe.name
    shutil.copy2(source_exe, exe)
    assert len(list(isolated.iterdir())) == 1, 'Portability test must start with just the EXE'
    environment = os.environ.copy()
    environment.update(PATH=str(Path(os.environ.get('SystemRoot', r'C:\Windows'))/'System32'),
                       PYTHONHOME=str(work/'nonexistent_python_home'),
                       PYTHONPATH=str(work/'nonexistent_python_path'), PYTHONNOUSERSITE='1')
    cases, checks = [], []
    def check(name, ok, detail=''):
        checks.append(dict(name=name, passed=bool(ok), detail=detail))
        if not ok:
            raise AssertionError(name+': '+detail)
    def invoke(name, arguments, expected_code=0):
        summary = work/(name+'_summary.json')
        command = [str(exe)]+list(map(str, arguments))+['--summary-json', str(summary)]
        start = time.perf_counter()
        completed = subprocess.run(command, cwd=cwd, env=environment,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   timeout=100, creationflags=subprocess.CREATE_NO_WINDOW)
        (work/(name+'_stdout.log')).write_bytes(completed.stdout)
        (work/(name+'_stderr.log')).write_bytes(completed.stderr)
        check(name+' process exit', completed.returncode == expected_code, str(completed.returncode))
        check(name+' JSON summary', summary.is_file(), str(summary))
        payload = json.loads(summary.read_text(encoding='utf-8'))
        check(name+' status', payload['status'] == ('ok' if expected_code == 0 else 'error'), payload['status'])
        runtime = payload['runtime']
        bundle = Path(runtime['bundle_root'])
        check(name+' frozen runtime', runtime['frozen'] is True)
        check(name+' relocated executable', Path(runtime['executable']) == exe)
        check(name+' independent output root', Path(runtime['software_root']) == isolated)
        for key in ('core_path', 'sample_path', 'numpy_module', 'matplotlib_module', 'matplotlib_data', 'tkinter_module', 'python_dll'):
            check(name+' bundled '+key, bool(runtime[key]) and Path(runtime[key]).is_relative_to(bundle), runtime[key])
        check(name+' isolated interpreter search path', all(Path(p).is_relative_to(bundle) for p in runtime['sys_path']), repr(runtime['sys_path']))
        cases.append(dict(name=name, returncode=completed.returncode, seconds=round(time.perf_counter()-start, 3), summary=payload))
        print(f'{name}: passed, {cases[-1]["seconds"]} s', flush=True)
        return payload

    first = invoke('portable_default_cli', ['--cli'])
    first_output = Path(first['output'])
    check('default output is next to EXE', first_output == isolated/'输出结果'/'最新结果')
    check('default period and sample count', first['metrics']['samples'] == 7155)
    check('default offline constraints', first['metrics']['offline_constraints_passed'])
    with np.load(APP/'输出结果'/'最新结果'/'轨迹数据.npz', allow_pickle=False) as expected:
        with np.load(first_output/'轨迹数据.npz', allow_pickle=False) as actual:
            mismatch = [key for key in expected.files if key not in actual or not np.array_equal(actual[key], expected[key])]
            check('default EXE arrays match source sample exactly', not mismatch, ', '.join(mismatch))
    external = isolated/'导入测试 圆角之外折线.svg'
    external.write_text('<svg xmlns="http://www.w3.org/2000/svg" fill="none" stroke="black"><path d="M0 0 H20 V10 H40"/></svg>', encoding='utf-8')
    gui_output = isolated/'界面输出 中文路径'
    second = invoke('desktop_external_svg', ['--self-check', '--svg', external,
                    '--width', 40, '--speed', 20, '--cycle-us', 2000, '--output', gui_output])
    gui = second['desktop_checks']
    for key in ('hidden_tk_created', 'svg_imported', 'background_computation', 'export_verified', 'page_jump_verified'):
        check('desktop '+key, gui[key])
    check('Tk uses bundled Tcl', Path(gui['tcl_library']).is_relative_to(Path(second['runtime']['bundle_root'])), gui['tcl_library'])
    check('custom job constraints', second['metrics']['offline_constraints_passed'])
    with np.load(gui_output/'轨迹数据.npz', allow_pickle=False) as data:
        check('custom 2000 us period', int(data['cycle_us']) == 2000 and np.allclose(np.diff(data['t']), .002, atol=1e-12))
        check('external path width was used', abs(float(np.ptp(data['target_x']))-40) < 1e-9)
    info = json.loads((gui_output/'规划信息.json').read_text(encoding='utf-8'))
    check('external SVG hash matches import', info['source_sha256'] == digest(external))
    for label, directory in (('default', first_output), ('desktop', gui_output)):
        metadata = json.loads((directory/'规划信息.json').read_text(encoding='utf-8'))
        check(label+' export hashes', all(digest(directory/name) == expected for name, expected in metadata['files'].items()))
        check(label+' runtime is offline', metadata['hardware_validated'] is False and metadata['pdo_packed'] is False)
    invalid = isolated/'不支持的文字.svg'
    invalid.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>unsupported</text></svg>', encoding='utf-8')
    invalid_output = isolated/'不得发布的异常结果'
    third = invoke('invalid_svg_rejected', ['--cli', '--svg', invalid, '--output', invalid_output], expected_code=1)
    check('invalid job has a readable reason', bool(third.get('error')))
    check('invalid job did not publish output', not invalid_output.exists())
    validation = dict(schema_version=1, validation_date=args.validation_date, software_version=manifest['software_version'],
                      executable=source_exe.name, exe_sha256=digest(source_exe), status='passed',
                      check_count=len(checks), passed=sum(c['passed'] for c in checks),
                      method='Relocated EXE only, empty working directory, Python excluded from PATH and invalid PYTHONHOME/PYTHONPATH; no clean-VM claim.',
                      installed_python_required=False, hardware_tested=False,
                      checks=checks, scenarios=cases)
    target = DEST/'打包验证.json'
    target.write_text(json.dumps(validation, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    manifest['validation_status'] = 'passed'
    manifest['validation_file'] = target.name
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    attach_release_summary()
    print(json.dumps(dict(status='passed', checks=len(checks), manifest=str(manifest_path), report=str(target)), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

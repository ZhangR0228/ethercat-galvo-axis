"""Prepare/verify this authorized JP4 programming run; does not invoke J-Link."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / 'agent/build/laser_jlink_20261117'
RELEASE = ROOT / '从站/激光/固件/最新固件/JP4'
RESULTS = ROOT / '从站/激光/测试结果/2026-11-17_jp4_jlink'
HEX = RELEASE / 'trajectory_laser_db25_jp4.hex'
EXPECTED_SHA = '3fff74fb516f8d2874ac3fd5deaeca6322de15742e8756970efad5f473803934'
EXPECTED_UID = [0x003A005A, 0x54535007, 0x20353947]
FLASH_BASE = 0x08000000
FLASH_SIZE = 0x80000


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def readjson(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def writejson(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def commands(name, lines):
    (WORK / (name + '.jlink')).write_text('\n'.join(lines) + '\n', encoding='ascii')


def prepare():
    WORK.mkdir(parents=True, exist_ok=True)
    assert not (WORK / 'pre_flash.bin').exists(), 'Do not overwrite an existing chip backup.'
    assert sha(HEX) == EXPECTED_SHA
    manifest = readjson(RELEASE / 'trajectory_laser_db25_jp4.manifest.json')
    assert manifest['hex_sha256'] == EXPECTED_SHA and manifest['host_watchdog_tests'] == 19
    memory = {}
    base = 0
    eof = False
    for line in HEX.read_text(encoding='ascii').splitlines():
        assert line.startswith(':') and not eof
        rec = bytes.fromhex(line[1:])
        assert len(rec) == rec[0] + 5 and sum(rec) % 256 == 0
        length, addr, kind, data = rec[0], int.from_bytes(rec[1:3], 'big'), rec[3], rec[4:-1]
        if kind == 0:
            for i, value in enumerate(data):
                p = base + addr + i
                assert FLASH_BASE <= p < FLASH_BASE + FLASH_SIZE and p not in memory
                memory[p] = value
        elif kind == 4:
            base = int.from_bytes(data, 'big') << 16
        elif kind == 1:
            eof = True
        else:
            assert kind == 5
    assert eof and min(memory) == FLASH_BASE
    assert len(memory) == max(memory) - min(memory) + 1
    expected = bytes(memory[p] for p in range(min(memory), max(memory) + 1))
    (WORK / 'expected.bin').write_bytes(expected)
    shutil.copy2(HEX, WORK / 'firmware.hex')
    assert sha(WORK / 'firmware.hex') == EXPECTED_SHA
    def p(name):
        return str(WORK / name)
    commands('backup', [
        'connect', 'r', 'h',
        f'savebin {p("pre_flash.bin")}, 0x08000000, 0x80000',
        f'savebin {p("uid.bin")}, 0x1FFF7A10, 0xC',
        f'savebin {p("device_id.bin")}, 0xE0042000, 0x4',
        f'savebin {p("flash_size.bin")}, 0x1FFF7A22, 0x2', 'exit',
    ])
    commands('program', [
        'connect', 'h', f'loadfile {p("firmware.hex")}',
        f'verifybin {p("expected.bin")}, 0x08000000',
        f'savebin {p("post_flash.bin")}, 0x08000000, 0x80000', 'exit',
    ])
    commands('resume', [
        'connect', 'r', 'g', 'sleep 100',
        'mem32 0x40020014 1', 'mem32 0x40020814 1',
        'mem32 0x40000400 1', 'mem32 0x40000438 1', 'exit',
    ])
    writejson(WORK / 'prepared.json', {
        'hex_sha256': EXPECTED_SHA, 'expected_bytes': len(expected),
        'device': 'STM32F407ZE', 'interface': 'SWD', 'speed_khz': 1000,
        'expected_uid': [f'{x:08X}' for x in EXPECTED_UID], 'programmed': False,
    })
    print(json.dumps({'prepared': True, 'expected_bytes': len(expected), 'work': str(WORK)}, ensure_ascii=False))


def verify_backup():
    assert (WORK / 'pre_flash.bin').stat().st_size == FLASH_SIZE
    uid_data = (WORK / 'uid.bin').read_bytes()
    assert len(uid_data) == 12
    uid = [int.from_bytes(uid_data[i:i + 4], 'little') for i in range(0, 12, 4)]
    assert uid == EXPECTED_UID, 'Connected target is not the recorded laser slave.'
    device_id = int.from_bytes((WORK / 'device_id.bin').read_bytes(), 'little')
    size_kb = int.from_bytes((WORK / 'flash_size.bin').read_bytes(), 'little')
    assert device_id & 0xFFF == 0x413 and size_kb * 1024 == FLASH_SIZE
    assert sha(WORK / 'firmware.hex') == EXPECTED_SHA == sha(HEX)
    data = {'backup_verified': True, 'uid_words': [f'{x:08X}' for x in uid],
            'device_id': f'0x{device_id:08X}', 'flash_bytes': FLASH_SIZE,
            'pre_flash_sha256': sha(WORK / 'pre_flash.bin'), 'programmed': False}
    writejson(WORK / 'backup_verification.json', data)
    print(json.dumps(data, ensure_ascii=False))


def verify_program():
    backup = readjson(WORK / 'backup_verification.json')
    assert backup['backup_verified'] and sha(WORK / 'pre_flash.bin') == backup['pre_flash_sha256']
    expected = (WORK / 'expected.bin').read_bytes()
    actual = (WORK / 'post_flash.bin').read_bytes()
    assert len(actual) == FLASH_SIZE and actual[:len(expected)] == expected
    assert sha(HEX) == sha(WORK / 'firmware.hex') == EXPECTED_SHA
    console = (WORK / 'program.console.log').read_text(encoding='utf-8-sig', errors='replace')
    assert 'Verify successful' in console
    report = dict(backup)
    report.update(programmed=True, jlink_verify='Verify successful',
                  verified_bytes=len(expected), independent_readback_match=True,
                  hex_sha256=EXPECTED_SHA, post_flash_sha256=sha(WORK / 'post_flash.bin'),
                  reset_and_go=False, electrical_and_optical_validation=False)
    writejson(WORK / 'programming_verification.json', report)
    print(json.dumps(report, ensure_ascii=False))


def finalize():
    report = readjson(WORK / 'programming_verification.json')
    assert report['independent_readback_match']
    resume = (WORK / 'resume.console.log').read_text(encoding='utf-8-sig', errors='replace')
    assert 'J-Link>r' in resume and 'J-Link>g' in resume and 'Script processing completed' in resume
    def reg(address):
        match = re.search(r'^' + address + r' = ([0-9A-Fa-f]{8})', resume, re.MULTILINE)
        assert match, address
        return int(match.group(1), 16)
    gpioa, gpioc, cr1, ccr2 = (reg(addr) for addr in ['40020014', '40020814', '40000400', '40000438'])
    assert not (gpioa & (1 << 1)) and not (gpioc & (1 << 2)) and not (cr1 & 1) and ccr2 == 0
    before = (WORK / 'pre_flash.bin').read_bytes()
    after = (WORK / 'post_flash.bin').read_bytes()
    assert before[0xC000:] == after[0xC000:]
    RESULTS.mkdir(parents=True, exist_ok=True)
    assert not (RESULTS / 'pre_flash.bin').exists(), 'Do not overwrite a previous programming run.'
    for path in WORK.iterdir():
        if path.is_file():
            shutil.copy2(path, RESULTS / path.name)
    report.update(
        programmed_to_target=True,
        programming_status='programmed and verified',
        programmed_at_utc=datetime.now(timezone.utc).isoformat(),
        client_date='2026-11-17',
        release_id='JP4-20261117-new-sequence-timeout',
        tool='SEGGER J-Link Commander V8.96 / SWD 1000 kHz',
        device='STM32F407ZE',
        hex=HEX.name,
        reset_and_go=True,
        backup_directory=str(RESULTS),
        software_timeout_hardware_retest=False,
        flash_unchanged_above_programmed_sectors=True,
        startup_output_register_snapshot={
            'GPIOA_ODR': f'0x{gpioa:08X}', 'GPIOC_ODR': f'0x{gpioc:08X}',
            'TIM3_CR1': f'0x{cr1:08X}', 'TIM3_CCR2': f'0x{ccr2:08X}',
            'MO_PA_low_and_PRR_stopped': True,
            'note': 'Single SWD register snapshot after reset/run and 100ms delay; not waveform or optical validation.',
        },
    )
    writejson(RESULTS / 'programming.json', report)
    old_record = readjson(RELEASE / 'trajectory_laser_db25_jp4.programming.json')
    writejson(RESULTS / 'previous_release_programming_record.json', old_record)
    writejson(RELEASE / 'trajectory_laser_db25_jp4.programming.json', report)
    manifestpath = RELEASE / 'trajectory_laser_db25_jp4.manifest.json'
    manifest = readjson(manifestpath)
    assert manifest['hex_sha256'] == report['hex_sha256']
    manifest.update(programmed_to_target=True,
                    programming_record='trajectory_laser_db25_jp4.programming.json',
                    programming_readback_verified=True,
                    electrical_and_optical_validation=False)
    writejson(manifestpath, manifest)
    print(json.dumps({k: report[k] for k in ['device', 'hex_sha256', 'verified_bytes', 'independent_readback_match', 'reset_and_go', 'backup_directory', 'electrical_and_optical_validation']}, ensure_ascii=False))


if __name__ == '__main__':
    {'prepare': prepare, 'verify-backup': verify_backup, 'verify-program': verify_program, 'finalize': finalize}[sys.argv[1]]()

"""Verify and document the JP4 stale-command fix without touching hardware."""
from pathlib import Path
import hashlib
import json
import shutil

ROOT = Path(__file__).resolve().parents[2]
FW = ROOT / '从站/激光/STM32源代码/control-test/STM32F407 Ethercat'
RELEASE = ROOT / '从站/激光/固件/最新固件/JP4'
HISTORY = ROOT / '从站/激光/固件/历史固件/20261117_旧命令超时修复前'
WORK = ROOT / 'agent/build/laser_stale_fix_20261117'
RESULTS = ROOT / '从站/激光/测试结果/2026-11-17_旧命令超时修复'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def readjson(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def writejson(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def inspect_hex(path):
    memory = {}
    base = 0
    eof = False
    for text in path.read_text(encoding='ascii').splitlines():
        assert text.startswith(':')
        rec = bytes.fromhex(text[1:])
        assert len(rec) == rec[0] + 5 and sum(rec) % 256 == 0
        size, addr, kind, data = rec[0], int.from_bytes(rec[1:3], 'big'), rec[3], rec[4:-1]
        assert not eof
        if kind == 0:
            for i, value in enumerate(data):
                address = base + addr + i
                assert 0x08000000 <= address < 0x08080000
                assert address not in memory
                memory[address] = value
        elif kind == 4:
            assert size == 2
            base = int.from_bytes(data, 'big') << 16
        elif kind == 2:
            assert size == 2
            base = int.from_bytes(data, 'big') << 4
        elif kind == 1:
            assert size == 0
            eof = True
        else:
            assert kind in (3, 5)
    assert eof and min(memory) == 0x08000000
    vectors = bytes(memory[0x08000000 + i] for i in range(8))
    stack, reset = int.from_bytes(vectors[:4], 'little'), int.from_bytes(vectors[4:], 'little')
    assert 0x20000000 <= stack <= 0x20020000
    assert reset & 1 and (reset & ~1) in memory
    return {'data_bytes': len(memory), 'start_address': hex(min(memory)), 'last_address': hex(max(memory)), 'initial_stack_pointer': hex(stack), 'reset_vector': hex(reset), 'checksum_and_flash_range': 'passed'}


def main():
    RESULTS.mkdir(parents=True, exist_ok=True)
    hexpath = RELEASE / 'trajectory_laser_db25_jp4.hex'
    manifestpath = RELEASE / 'trajectory_laser_db25_jp4.manifest.json'
    manifest = readjson(manifestpath)
    host = readjson(WORK / 'host/regression_result.json')
    baseline = readjson(WORK / 'host_before/regression_result.json')
    old_manifest = readjson(HISTORY / 'trajectory_laser_db25_jp4.manifest.json')
    previous_programming = readjson(HISTORY / 'trajectory_laser_db25_jp4.programming.json')
    assert host['passed'] and not baseline['passed']
    assert all(case['passed'] for case in host['tests'])
    tests_text = (WORK / 'host/test_trajectory_watchdog.log').read_text(encoding='utf-8-sig')
    assert 'RESULT 19/19 passed' in tests_text
    assert 'first_off=20ms age=11ms replay_duration=200ms EMITTING=0' in tests_text
    assert 'FAIL duplicate_old_mark_200ms' in (WORK / 'host_before/test_trajectory_watchdog.log').read_text(encoding='utf-8-sig')
    assert digest(hexpath) == manifest['hex_sha256']
    assert manifest['hex_sha256'] != old_manifest['hex_sha256']
    # Match ARM build inputs to the exact inputs executed by the host regression.
    built = {row['path']: row['sha256'] for row in manifest['source_files']}
    for row in host['source_files']:
        path = FW / row['path']
        relative = path.relative_to(ROOT).as_posix()
        assert digest(path) == row['sha256'] == built[relative]
    for rel in ['Core/Src/laser_control.c', 'Core/Src/gpio.c', 'Core/Inc/laser_board_jp4.h']:
        path = (FW / rel).relative_to(ROOT).as_posix()
        old = next(row['sha256'] for row in old_manifest['source_files'] if row['path'] == path)
        assert built[path] == old, ('JP4 or power control unexpectedly changed', rel)
    build_log = (RELEASE / 'trajectory_laser_db25_jp4.build.log').read_text(encoding='utf-8-sig', errors='replace')
    assert '1 succeeded, 0 failed' in build_log
    image = inspect_hex(hexpath)
    for name in ['regression_result.json', 'test_jp4.log', 'test_trajectory_watchdog.log']:
        shutil.copy2(WORK / 'host' / name, RESULTS / name)
    shutil.copy2(WORK / 'host_before/test_trajectory_watchdog.log', RESULTS / 'before_fix_reproduction.log')
    release_id = 'JP4-20261117-new-sequence-timeout'
    manifest.update(
        release_id=release_id,
        validation='ARM Compiler 6.24 build; actual laser_control.c/gpio.c host regression plus 19 actual trajectory_laser.c GPIO tests. No board or optical validation.',
        programmed_to_target=False,
        command_timeout_ms=10,
        command_freshness='first command or next 16-bit sequence; duplicate PDO does not refresh',
        frame_counter_semantics='received PDO count including duplicates and faulted frames; not an application heartbeat',
        host_regression_report=(RESULTS / 'regression_result.json').relative_to(ROOT).as_posix(),
        host_watchdog_tests=19,
        legacy_programming_record=(HISTORY / 'trajectory_laser_db25_jp4.programming.json').relative_to(ROOT).as_posix(),
        hex_structure_check=image,
    )
    writejson(manifestpath, manifest)
    # The old successful flash record belongs to the old HEX, not this new build.
    writejson(RELEASE / 'trajectory_laser_db25_jp4.programming.json', {
        'release_id': release_id,
        'hex': hexpath.name,
        'hex_sha256': manifest['hex_sha256'],
        'programmed_to_target': False,
        'programming_status': 'not performed for this build',
        'electrical_and_optical_validation': False,
        'previous_recorded_programming': {
            'record': manifest['legacy_programming_record'],
            'hex_sha256': previous_programming['hex_sha256'],
            'programmed_at_utc': previous_programming['programmed_at_utc'],
            'note': 'Historical record only; no current target readback or programming was performed.',
        },
    })
    summary = {
        'release_id': release_id, 'client_date': '2026-11-17',
        'root_cause': 'Every repeated PDO previously refreshed the last-frame tick.',
        'changes': ['Only first/next sequence refreshes command freshness.', 'Check the previous deadline before accepting a late new frame.', 'Duplicates cannot change positive power or reapply an old ON request.', 'Restrictive OFF is accepted even with unchanged sequence.', 'Repeated reset frames cannot continually clear timeout.', 'Existing PDO, JP4, power conversion, sequence fault and 10ms setting retained.'],
        'baseline_reproduction': 'failed as expected on original C implementation',
        'actual_firmware_host_tests': {'passed': 19, 'total': 19, 'replay_ms': 200, 'age_at_off_in_1ms_host_simulation': 11},
        'jp4_gpio_256_code_regression': 'passed',
        'arm_build': 'passed; existing legacy assembler/SSC warnings remain',
        'hex_sha256': manifest['hex_sha256'], 'hex': hexpath.relative_to(ROOT).as_posix(),
        'hex_structure_check': image,
        'hardware_programmed': False, 'hardware_tested': False, 'optical_tested': False,
        'limitations': ['Expiry acts when command/service processing runs; no independent hardware watchdog added.', 'EMITTING is a software state, not measured optical emission.', 'Existing HMI commissioning/protection verification flags were not set true.', 'No frontend control modes or TwinCAT runtime configuration changed.'],
    }
    writejson(RESULTS / 'verification.json', summary)
    notes = f'''激光 JP4 固件：旧命令超时修复说明  2026-11-17

一、日常控制保持简单
支持开光、关光、调整功率；不增加操作按钮、PDO字段或外部联锁状态机。
功率输入仍为 0~1000（0~100% 的指令值），内部转换为 IP0~IP7 的 0~255 功率码；不代表实测光功率瓦数。
主站周期程序自动递增16位序号。既有 TwinCAT LaserStream 已每扫描周期递增；操作人员不需要手动输入序号。
引脚、20kHz PRR、MO预备延时和功率锁存时序沿用原 JP4 固件。

二、旧命令超时失败的原因及修改
旧代码每次接收 PDO 都刷新时间，即使序号不变，所以不断重发旧 MARK 200ms 也可能一直回报 EMITTING。
新代码只在第一条命令、合法的下一序号或新的关光复位命令时刷新命令活性时间；重复旧帧不再续期。
保留10ms阈值：年龄超过10ms时，由下一次命令处理/Service锁存 TIMEOUT_FAULT 并关断 PA、MO、PRR，清零功率。
重复旧开光和同序号的正功率修改不重新执行；限制性的关光命令即使序号未变也能关断。
迟到的新序号不能掩盖已经发生的超时。故障复位仍用原有的“撤销出光请求 + 新序号 + FAULT_RESET”，未增加复位步骤。
重复同一复位帧不能不断清除超时。接收帧计数仍统计所有PDO，不能用它代替序号活性判断。

三、最小主站命令说明（8字节 RxPDO 保持不变）
字段顺序：DutyPermille / SegmentId / Sequence / ControlFlags，各16位；TxPDO仍为6字节。
普通关光：Duty=0，SegmentId=0，Flags=0x0000。
开光/调功率：Duty=所需0~1000，SegmentId可固定为1，Flags=0x0301；Sequence由周期任务连续+1。
首次开光时固件自动执行MO预备延时，随后才允许PA；周期发送应持续进行，例如现有1ms任务。
复位故障：Duty=0，SegmentId=0，Flags=0x8000，使用新的Sequence；之后先保持关光，再发新的开光请求。
同序号不能用于反复设置不同正功率；调功率也应随下一条新序号发送。
现有前端的测试脉冲长度、修改功率流程和工程验收标志没有在本次修改中改变。

四、已完成验证
使用实际trajectory_laser.c与laser_control.c代码，配合主机GPIO寄存器模型，不是另写Python逻辑来代替固件。
原始代码复现：重复旧MARK超时测试失败，与用户现象一致。
修复后：19/19项通过；正常开关光、功率更新、连续新命令、重复200ms、完全停帧、迟到帧、重复复位、序号/时钟回绕均覆盖。
1ms主机仿真中，最后新命令在9ms，20ms（年龄11ms）已关断，重复持续200ms仍保持EMITTING=0。
原JP4引脚、256个功率码、锁存顺序、MO预备与强制关光寄存器回归通过。
Arm Compiler 6.24编译通过；已有SSC及旧汇编器警告保留，未修改这些模块。
Intel HEX校验和、地址范围和向量表检查通过，共{image['data_bytes']}字节数据。

五、当前交付和实机复测
最新HEX：trajectory_laser_db25_jp4.hex
SHA256：{manifest['hex_sha256']}
版本标识：{release_id}
该文件本次尚未烧录，实机、示波器和光学测试尚未执行；旧板不会因为替换电脑上的HEX而自行更新。
复测先保持激光器出光链断开，仅检查从站状态和输出：正常新序号可开关/调功率；冻结最后一条MARK并持续发约200ms，应TIMEOUT_FAULT=1、EMITTING=0。
恢复新序号后故障仍应保持；发送原有的新关光复位命令，再正常开光，才允许恢复。
软件EMITTING和GPIO模型不等于光学检测结果；本次没有把HMI保护验收标志改为TRUE。
本机制依赖MCU继续执行命令处理或Service；未新增独立硬件看门狗，也未给出未经实测的物理关光延迟保证。

旧版HEX、烧录记录及相关源码已保留在：从站/激光/固件/历史固件/20261117_旧命令超时修复前。
复现和回归日志：从站/激光/测试结果/2026-11-17_旧命令超时修复。
'''
    (RELEASE / '旧命令超时修复说明.txt').write_text(notes, encoding='utf-8')
    (RESULTS / '修复与复测说明.txt').write_text(notes, encoding='utf-8')
    print(json.dumps({
        'release': str(hexpath), 'sha256': manifest['hex_sha256'], 'host_tests': '19/19 passed',
        'ARM_build': 'passed', 'HEX_data_bytes': image['data_bytes'],
        'source_hashes_match_host_and_ARM_build': True, 'programmed': False,
        'report': str(RESULTS / 'verification.json'),
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()

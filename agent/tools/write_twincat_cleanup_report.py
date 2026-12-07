"""Summarize actual local cleanup evidence; never modifies C: or the registry."""
from pathlib import Path
import hashlib
import json
import re

ROOT = Path(__file__).resolve().parents[2]
RECORDS = ROOT / 'agent' / 'twincat_cleanup_20261114'


def read(name):
    return json.loads((RECORDS / name).read_text(encoding='utf-8-sig'))


def main():
    audit, final, checks = read('audit.json'), read('verify.json'), read('final_checks.json')
    results = {row['Id']: row for row in read('uninstall_results.json')}
    results.update({row['Id']: row for row in read('uninstall_retry_results.json')})
    recovered = read('virtualmp_recovered_result.json')
    results[recovered['Id']] = recovered
    assert len(results) == len(audit['Products']) == 124
    assert all(row['Code'] in (0, 1605, 1614, 3010) for row in results.values())
    assert not final['Products'] and not final['Roots'] and not final['Drivers']
    assert checks['SscExeExists'] and checks['EthercatToolConfigPreserved']
    assert checks['VMwareOriginalPathRestored']
    assert checks['TwinCATPathEntries'] == []
    assert checks['TwinCATDirVariable'] is None and checks['TwinCATSdkVariable'] is None
    assert all(not Path(row['Path']).exists() for row in audit['Roots'])
    driver_store = (RECORDS / 'driver_store_final.txt').read_text(encoding='utf-8-sig')
    packages = [block for block in re.split(r'\n\s*\n', driver_store)
                if re.search(r'Provider Name:\s*Beckhoff', block, re.I)]
    assert not packages
    network = (RECORDS / 'network_components_final.txt').read_text(encoding='utf-8-sig')
    pending = [line.strip() for line in network.splitlines() if re.search('TwinCAT|Beckhoff|TcRte|TcEther', line, re.I)]
    backup = RECORDS / 'legacy_projects_and_config.zip'
    digest = hashlib.sha256(backup.read_bytes()).hexdigest()
    assert digest == '92539e62ed563147893c56aa98da8dbd39133b14a820267c139901d7eeabb847'
    original_bytes = sum(row['Bytes'] or 0 for row in audit['Roots'])
    summary = dict(time=checks['Time'], complete=not pending,
                   software_and_file_cleanup_complete=True, registered_twincat_products=0,
                   native_msi_uninstalls=124, removed_driver_packages=7,
                   remaining_beckhoff_driver_packages=0, loaded_twincat_drivers=0,
                   removed_directory_roots=[row['Path'] for row in audit['Roots']],
                   initial_target_directory_bytes=original_bytes,
                   initial_target_directory_gib=round(original_bytes / 1024**3, 3),
                   persistent_twincat_environment_entries_remaining=0,
                   pending_network_history=pending,
                   pending_history_guid='{111cfb21-adf0-4b65-bedb-645d90ac1ba9}',
                   pending_history_error='SPAPI_E_INVALID_CLASS (0x800F0206)',
                   protected_network_database_modified_directly=False,
                   automatic_restart_performed=False,
                   ssc_tool_preserved=True, ethercat_ssc_configuration_preserved=True,
                   wlan=checks['Wlan'], vmware_original_com_path_restored=True,
                   backup=dict(path=str(backup),bytes=backup.stat().st_size,files=1177,sha256=digest),
                   next_step='保存工作后重启，再复查历史网卡登记；不保证重启会自动删除该条记录。')
    (RECORDS / 'cleanup_summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    paths = '\n'.join('  '+row['Path'] for row in audit['Roots'])
    text = f'''C 盘旧 TwinCAT 清理记录
核验时间：{checks['Time']}

状态：软件、驱动包和文件目录已清理；仍有一条 Windows 历史网卡登记待复查。

已完成
  124 个 TwinCAT MSI 组件全部通过 Windows Installer 正常卸载。
  7 个 Beckhoff/TwinCAT 驱动包已从 Driver Store 正常移除。
  当前注册的 TwinCAT MSI：0；当前加载的 TwinCAT 驱动：0。
  已清除 TwinCAT RT-Ethernet 过滤器和 TwinCAT Ethernet Protocol 网络组件。
  已删除以下 9 处目录，原文件合计约 {original_bytes / 1024**3:.2f} GiB：
{paths}
  已移除机器 PATH 中 C:\\TwinCAT\\Common64、C:\\TwinCAT\\Common32，
  以及 TWINCAT3DIR、TWINCATSDK 环境变量。
  已清除 TwinCAT3、TwinCAT3 Functions 和用户 TcXaeShell 注册表分支。

保留
  EtherCAT Slave Stack Code Tool（SSC）及 ET9300 配置。
  E:\\IFOV 当前工作区、从站源码、固件和新 TwinCAT 接入包。
  Wi-Fi 已核验为 Up，未执行网络重置或自动重启。
  VMware 通知 DLL 的错误原路径曾临时修正，以正常卸载 TwinCAT 网络组件；
  操作后已恢复原注册值。没有卸载 VMware 或改写其程序文件。

备份
  文件：{backup}
  1177 个旧文件，包括 TwinCAT Project1 工程、旧配置和原安装目录中的资料。
  大小：{backup.stat().st_size} 字节。
  SHA-256：{digest}
  另有注册表导出、环境变量修改前记录和逐组件 MSI 卸载日志。

尚未清除的记录
  {chr(10).join(pending) if pending else '无'}
  GUID：{{111cfb21-adf0-4b65-bedb-645d90ac1ba9}}
  Windows 返回 SPAPI_E_INVALID_CLASS (0x800F0206)。未枚举到对应的实际网卡、
  IP 接口或加载驱动，但它的历史记录仍在受保护的 NetworkSetup2 配置库中。
  本次未强改该数据库或对整个网络执行重置。
  建议保存工作后重启，再复查此条记录；不能把重启视为已经完成清除。

复核工具
  agent/tools/cleanup_twincat.ps1 -Mode Verify（只读）
  cleanup_summary.json、verify.json、final_checks.json 是机器可读证据。
'''
    (RECORDS / '清理结果.txt').write_text(text, encoding='utf-8-sig')
    print(json.dumps(dict(msi_uninstalled=124,driver_packages_removed=7,directories_removed=9,
                         pending_network_history=len(pending),fully_complete=not pending,
                         report=str(RECORDS/'清理结果.txt'),backup=str(backup)),ensure_ascii=False))


if __name__ == '__main__':
    main()

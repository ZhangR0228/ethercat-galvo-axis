"""Read-only native TwinCAT ADS probe; never activates, downloads or writes PDOs."""
from pathlib import Path
from datetime import datetime, timezone
import ctypes as C
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / '主站' / 'IFOV控制台'
sys.path.insert(0, str(BASE))
from ifov_console.ads import AdsTransport, USHORT


def main():
    report = dict(timestamp_utc=datetime.now(timezone.utc).isoformat(),
                  read_only=True, ads_writes=False, ports=[])
    transport = AdsTransport(port=851)
    transport.local_port = int(transport.dll.AdsPortOpenEx())
    report['local_port'] = transport.local_port
    if transport.local_port:
        try:
            transport.dll.AdsSyncSetTimeoutEx(transport.local_port, 500)
            rc = int(transport.dll.AdsGetLocalAddressEx(transport.local_port, C.byref(transport.addr)))
            report['address_error'] = rc
            report['netid'] = '.'.join(map(str, transport.addr.netId))
            if not rc:
                for port in (10000, 851, 852):
                    transport.addr.port = port
                    state, device = USHORT(), USHORT()
                    rc = int(transport.dll.AdsSyncReadStateReqEx(
                        transport.local_port, C.byref(transport.addr), C.byref(state), C.byref(device)))
                    report['ports'].append(dict(port=port, error=rc, ads_state=state.value, device_state=device.value))
        finally:
            transport.close()
    else:
        report['error'] = 'AdsPortOpenEx returned 0: native Router client port could not be opened'
    dest = ROOT / 'agent' / 'build' / 'ifov_live_laser_20261117'
    dest.mkdir(parents=True, exist_ok=True)
    (dest / 'runtime_probe.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()

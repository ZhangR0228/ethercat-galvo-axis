from pathlib import Path
import ctypes as C
import importlib.util,json,math,struct,sys,tempfile,time,unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
CORE=BASE.parent/'TwinCAT轨迹播放器'
sys.path.insert(0,str(BASE));sys.path.insert(0,str(CORE/'tools'))
from ifov_console.protocol import Request,Status,VERSION,validate_request,set_path
from ifov_console.controller import Controller,apply_values
from ifov_console.ads import AdsTransport
from ifov_console.selftest import run

spec=importlib.util.spec_from_file_location('ifov_console_scalar_st',BASE/'tests'/'st_runner.py')
runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)


class GateRig:
    def __init__(self):
        self.fb=runner.ScalarST(str(BASE/'plc'/'POU'/'FB_IFOV_HmiGate.st'))
        self.now=100000000
        self.inputs=dict(xSnapshotOk=True,xResourcesIdle=True,udiSession=123,udiHeartbeat=0,udiCommandId=0,uiRequestedMode=10,uiCommand=0)
        self.scan()
        self.scan(udiHeartbeat=1)
    def scan(self,dt=10000,**values):
        self.now+=dt;self.inputs.update(values)
        return self.fb.scan(**self.inputs,ulNow100ns=self.now)
    def command(self,command,mode=10,**values):
        return self.scan(uiCommand=command,uiRequestedMode=mode,
            udiCommandId=(self.inputs['udiCommandId']+1)&0xffffffff or 1,udiHeartbeat=(self.inputs['udiHeartbeat']+1)&0xffffffff,**values)


class GateSourceTests(unittest.TestCase):
    def test_initial_saved_request_cannot_autostart(self):
        fb=runner.ScalarST(str(BASE/'plc'/'POU'/'FB_IFOV_HmiGate.st'))
        args=dict(xSnapshotOk=True,xResourcesIdle=True,udiSession=123,udiHeartbeat=3,udiCommandId=1,uiRequestedMode=10,uiCommand=1)
        for i in range(100):
            result=fb.scan(**args,ulNow100ns=10000000+i*10000)
            self.assertFalse(result['xOwned'])
    def test_acquire_requires_live_heartbeat(self):
        rig=GateRig();result=rig.command(1)
        self.assertTrue(result['xOwned']);self.assertEqual(result['uiMode'],10)
    def test_mode_exclusivity_and_parameter_commands(self):
        rig=GateRig();rig.command(1)
        result=rig.command(1,20);self.assertEqual(result['uiReject'],4);self.assertEqual(result['uiMode'],10)
        result=rig.command(20);self.assertFalse(result['xCommandPulse']);self.assertEqual(result['uiReject'],6)
        result=rig.command(13);self.assertTrue(result['xCommandPulse'])
    def test_heartbeat_loss_while_scans_continue(self):
        rig=GateRig();rig.command(1)
        for _ in range(501):result=rig.scan()
        self.assertFalse(result['xOwned']);self.assertTrue(result['xStop']);self.assertTrue(result['xLost'])
    def test_foreign_session_does_not_refresh_owner_lease(self):
        rig=GateRig();rig.command(1)
        for i in range(510):result=rig.scan(udiSession=456,udiHeartbeat=i)
        self.assertFalse(result['xOwned'])
    def test_clock_freeze_gap_and_rollback_revoke_owner(self):
        for dt in (0,30000,-10000):
            rig=GateRig();rig.command(1);result=rig.scan(dt=dt)
            self.assertFalse(result['xOwned']);self.assertTrue(result['xStop'])
    def test_stale_command_and_duplicate_are_not_replayed(self):
        rig=GateRig();rig.command(1);result=rig.command(10)
        self.assertTrue(result['xCommandPulse'])
        result=rig.scan();self.assertFalse(result['xCommandPulse'])
        result=rig.scan(udiCommandId=1,uiCommand=13);self.assertFalse(result['xCommandPulse'])
    def test_counter_wrap_is_accepted_once(self):
        rig=GateRig();rig.command(1);rig.fb.values['udiSeenCommand']=0xffffffff
        result=rig.scan(udiCommandId=1,uiCommand=10,udiHeartbeat=3)
        self.assertTrue(result['xCommandPulse']);self.assertEqual(result['udiAckCommand'],1)
    def test_busy_ownership_rejected(self):
        rig=GateRig();result=rig.command(1,xResourcesIdle=False)
        self.assertFalse(result['xOwned']);self.assertEqual(result['uiReject'],3)
    def test_torn_snapshot_cannot_execute(self):
        rig=GateRig();result=rig.command(1,xSnapshotOk=False)
        self.assertFalse(result['xOwned']);self.assertFalse(result['xCommandPulse'])
    def test_release_and_global_stop_revoke_owner(self):
        for command in (2,3):
            rig=GateRig();rig.command(1);result=rig.command(command)
            self.assertTrue(result['xStop']);self.assertFalse(result['xOwned']);self.assertEqual(result['uiMode'],0)


class PulseSourceTests(unittest.TestCase):
    def make(self):
        fb=runner.ScalarST(str(BASE/'plc'/'POU'/'FB_IFOV_TestPulse.st'))
        self.time=100000000
        self.inputs=dict(xEnabled=True,xReady=True,xHold=False,xStop=False)
        return fb
    def scan(self,fb,dt=10000,**values):
        self.time+=dt;self.inputs.update(values)
        return fb.scan(**self.inputs,ulNow100ns=self.time)
    def test_hold_before_ready_cannot_fire(self):
        fb=self.make()
        for _ in range(200):self.assertFalse(self.scan(fb,xHold=True)['xRequest'])
        self.scan(fb,xHold=False)
        self.assertTrue(self.scan(fb,xHold=True)['xRequest'])
    def test_pulse_is_exactly_at_most_100ms_and_cannot_repeat_held(self):
        fb=self.make();self.scan(fb);self.scan(fb)
        result=self.scan(fb,xHold=True);self.assertTrue(result['xRequest'])
        count=1
        for _ in range(300):
            result=self.scan(fb);count+=int(result['xRequest'])
        self.assertEqual(count,100)
        self.scan(fb,xHold=False)
        self.assertTrue(self.scan(fb,xHold=True)['xRequest'])
    def test_stop_readiness_loss_and_clock_gap_do_not_auto_rearm(self):
        for patch in ({'xStop':True},{'xReady':False},{'xEnabled':False}):
            fb=self.make();self.scan(fb);self.scan(fb);self.scan(fb,xHold=True)
            self.assertFalse(self.scan(fb,**patch)['xRequest'])
            self.assertFalse(self.scan(fb,xStop=False,xReady=True,xEnabled=True)['xRequest'])
        fb=self.make();self.scan(fb);self.scan(fb);self.scan(fb,xHold=True)
        self.assertFalse(self.scan(fb,dt=30000)['xRequest'])
        self.assertFalse(self.scan(fb)['xRequest'])


class ProtocolTests(unittest.TestCase):
    def test_fixed_wire_layout_and_roundtrip(self):
        self.assertEqual(C.sizeof(Request),368);self.assertEqual(C.sizeof(Status),270)
        request=Request.new();apply_values(request,{'lrPosition':12.5,'uiPower':25,'sJobFile':'E:\\jobs\\job.ifov'})
        other=Request.from_buffer_copy(bytes(request));self.assertEqual(other.lrPosition,12.5);self.assertEqual(other.uiPower,25)
    def test_invalid_numbers_and_paths_rejected(self):
        for value in (math.nan,math.inf,-math.inf,1e7):
            request=Request.new();request.lrGalvoX=value
            with self.assertRaises(ValueError):validate_request(request)
        for path in ('','中文.ifov','a'*256,'ab\x00c'):
            with self.assertRaises(ValueError):set_path(Request.new(),path)
    def test_no_raw_pdo_or_commissioning_flag_writes(self):
        transport=object.__new__(AdsTransport)
        for symbol in ('GVL_IFOV.qLaserFlags','GVL_IFOV_HMI.xLaserDebugCommissioned','GVL_IFOV.xLaserHeartbeatProtectionVerified'):
            with self.assertRaises(ValueError):transport.write(symbol,b'\x01')
    def test_framed_commit_order(self):
        transport=object.__new__(AdsTransport);transport.guard=0;writes=[]
        transport.write=lambda n,v:writes.append((n,v))
        transport.write_request(Request.new())
        self.assertEqual(struct.unpack('<I',writes[0][1])[0],1)
        self.assertEqual(len(writes[1][1]),368)
        self.assertEqual(struct.unpack('<I',writes[2][1])[0],2)
    def test_stable_snapshot_and_version_check(self):
        transport=object.__new__(AdsTransport);s=Status();s.udiMagic=0x534F5649;s.uiVersion=VERSION
        transport.read=lambda name,size:struct.pack('<I',2) if name.endswith('udiStatusGuard') else bytes(s)
        self.assertEqual(transport.read_status().uiVersion,VERSION)
        s.uiVersion=99
        with self.assertRaises(RuntimeError):transport.read_status()
    def test_demo_executable_smoke(self):
        self.assertTrue(run()['successful'])
    def test_7155_point_demo_job_load_validate_play_and_finish(self):
        from ifov_console.demo import DemoTransport
        from ifov_console.selftest import Clock
        clock=Clock();demo=DemoTransport(clock);r=Request.new()
        def send(command=None,dt=.01):
            clock.advance(dt);r.udiHeartbeat+=1
            if command is not None:r.udiCommandId+=1;r.uiCommand=command
            demo.write_request(r);return demo.read_status()
        send();send();r.uiMode=50;send(1);send(53)
        r.lrGalvoX=0;r.lrGalvoY=0;send(20);send(21);send(dt=.06);send(50)
        r.lrWorkXMin=0;r.lrWorkYMin=-10;r.lrWorkXMax=120;r.lrWorkYMax=10;send(51)
        send(2);r.uiMode=40;send(1)
        with tempfile.TemporaryDirectory() as directory:
            data=BASE/'examples'/'sample.ifov';target=Path(directory)/'job.ifov';target.write_bytes(data.read_bytes())
            set_path(r,str(target));s=send(40)
            self.assertEqual(s.udiPointCount,7155);self.assertEqual(s.udiLaserPointCount,5143)
            self.assertTrue(send(41).has(12));send(10);send(42)
            for _ in range(75):s=send(dt=.1)
            self.assertEqual(s.udiPointIndex,7154);self.assertTrue(s.has(14));self.assertFalse(s.has(10))
            final_position=s.lrAxisPos;s=send(dt=.1)
            self.assertAlmostEqual(s.lrAxisPos,final_position)


class WorkerTests(unittest.TestCase):
    def until(self,condition,seconds=3):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            if condition():return
            time.sleep(.01)
        self.fail('Timed out waiting for demo worker')
    def test_acknowledged_axis_command_and_reconnect_drops_ownership(self):
        c=Controller()
        try:
            c.connect('demo');self.until(lambda:c.status is not None and c.status.has(0))
            c.submit(1,10);self.until(lambda:c.status and c.status.uiMode==10)
            c.submit(10,10);self.until(lambda:c.status.has(5))
            c.submit(13,10,lrPosition=.2,lrVelocity=2);self.until(lambda:abs(c.status.lrAxisPos-.2)<1e-6)
            c.stop_all();self.until(lambda:not c.status.has(1))
            c.disconnect();self.until(lambda:not c.connected)
            old_session=c.request.udiSession;c.connect('demo');self.until(lambda:c.status is not None and c.status.has(0))
            self.assertNotEqual(c.request.udiSession,old_session);self.assertFalse(c.status.has(1));self.assertFalse(c.status.has(5))
        finally:
            c.disconnect()
            if c.thread:c.thread.join(1)

    def test_foreign_owner_connection_does_not_write_any_mailbox(self):
        from ifov_console.demo import DemoTransport
        transport=DemoTransport();writes=[]
        original_connect=transport.connect
        def connect():
            s=original_connect();s.udiFlags|=2;s.udiOwnerSession=999
            return s
        transport.connect=connect
        transport.write_request=lambda request:writes.append(bytes(request))
        c=Controller()
        with patch('ifov_console.demo.DemoTransport',return_value=transport):
            c.connect('demo');c.thread.join(2)
        self.assertFalse(c.connected);self.assertEqual(writes,[])

    def test_laser_off_preempts_pending_ack_and_discards_queued_start(self):
        from ifov_console.demo import DemoTransport
        class DelayedAck(DemoTransport):
            def __init__(self):super().__init__();self.writes=[];self.delayed=False
            def write_request(self,request):
                self.writes.append((request.udiCommandId,request.uiCommand))
                super().write_request(request)
                if request.uiCommand==34:self.delayed=True
            def read_status(self):
                status=super().read_status()
                if self.request.uiCommand==34:status.udiAckCommand=0
                return status
        transport=DelayedAck();c=Controller()
        try:
            with patch('ifov_console.demo.DemoTransport',return_value=transport):
                c.connect('demo');self.until(lambda:c.status is not None and c.status.has(0))
            c.submit(1,30);self.until(lambda:c.status and c.status.uiMode==30)
            c.submit(30,30);self.until(lambda:c.status.has(8))
            c.submit(31,30,uiPower=100);self.until(lambda:c.status.has(9))
            c.submit(33,30,uiPower=100,udiLaserOnMs=5000);self.until(lambda:c.status.has(10))
            c.submit(34,30,uiPower=200);self.until(lambda:transport.delayed)
            c.submit(33,30,uiPower=300,udiLaserOnMs=1000)
            c.submit(32,30)
            self.until(lambda:c.status and not c.status.has(9) and not c.status.has(10))
            self.until(lambda:any(command==32 for _,command in transport.writes))
            off_index=next(i for i,(_,command) in enumerate(transport.writes) if command==32)
            self.assertFalse(any(command==33 for _,command in transport.writes[off_index:]))
            self.assertTrue(c.commands.empty())
        finally:
            c.disconnect()
            if c.thread:c.thread.join(1)


if __name__=='__main__':unittest.main(verbosity=2)

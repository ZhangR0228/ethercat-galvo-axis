"""Hold/release race and timeout tests; no ADS DLL or hardware is opened."""
import time
import unittest
from unittest.mock import patch

from ifov_console.controller import Controller
from ifov_console.demo import DemoTransport
from ifov_console.hold_to_fire import HoldToFire
from ifov_console.protocol import Request,Status


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.flow=HoldToFire();self.s=Status();self.s.udiFlags=1
        self.s.uiLaserEcState=8;self.s.udiCapabilities=12;self.s.udiScan=1

    def owned(self):
        self.s.udiFlags|=2;self.s.udiOwnerSession=42;self.s.uiMode=30

    def start_preparing(self):
        self.owned();self.s.udiFlags|=256
        self.flow.press(20,self.s,42,10.)
        self.assertEqual(self.flow.next_command(self.s,42,10.)[0],31)

    def start_firing(self):
        self.start_preparing();self.flow.acknowledge(31,0,'ok')
        self.s.udiFlags|=512
        self.flow.next_command(self.s,42,10.1)
        self.assertFalse(self.flow.firing)
        self.flow.next_command(self.s,42,10.2)
        self.assertFalse(self.flow.firing,'Same scan must not arm the pulse')
        self.s.udiScan+=1
        self.flow.next_command(self.s,42,10.3)
        self.assertTrue(self.flow.firing)

    def test_release_during_claim_or_prepare_ignores_late_ack(self):
        for command in (1,31):
            self.setUp()
            if command==31:self.start_preparing()
            else:
                self.flow.press(20,self.s,42,10.)
                self.assertEqual(self.flow.next_command(self.s,42,10.)[0],1)
            self.flow.release();self.flow.acknowledge(command,0,'late success')
            self.s.udiFlags|=512;self.owned()
            self.assertTrue(self.flow.stop_requested)
            self.assertIsNone(self.flow.next_command(self.s,42,11.))
            self.assertFalse(self.flow.firing)

    def test_timeout_no_retrigger_until_release(self):
        self.start_firing();self.flow.advance(self.s,42,15.301)
        self.assertFalse(self.flow.firing);self.assertTrue(self.flow.stop_requested)
        self.flow.stop_sent();self.flow.acknowledge(3,0,'ok')
        self.assertEqual(self.flow.phase,'spent')
        self.assertFalse(self.flow.press(20,self.s,42,16.))
        self.assertIsNone(self.flow.next_command(self.s,42,16.))
        self.flow.release();self.assertTrue(self.flow.press(20,self.s,42,16.))

    def test_five_second_boundary(self):
        self.start_firing()
        self.assertAlmostEqual(self.flow.deadline,15.3)
        self.flow.advance(self.s,42,15.299)
        self.assertTrue(self.flow.firing)
        self.assertFalse(self.flow.stop_requested)
        self.flow.advance(self.s,42,15.3)
        self.assertFalse(self.flow.firing)
        self.assertTrue(self.flow.stop_requested)

    def test_release_while_firing_is_immediate_in_request_state(self):
        self.start_firing();self.flow.advance(self.s,42,12.3)
        self.assertTrue(self.flow.firing)
        self.flow.release()
        self.assertFalse(self.flow.firing);self.assertTrue(self.flow.stop_requested)

    def test_preparation_failure_is_not_retried(self):
        self.start_preparing();self.flow.acknowledge(31,300,'permission missing')
        self.assertTrue(self.flow.stop_requested);self.assertFalse(self.flow.firing)
        self.assertIsNone(self.flow.next_command(self.s,42,10.1))
        self.assertIn('permission missing',self.flow.messages[-1])

    def test_prepare_deadline_cancels_pending_command(self):
        self.start_preparing();self.flow.advance(self.s,42,13.01)
        self.assertTrue(self.flow.stop_requested)
        self.flow.acknowledge(31,0,'late')
        self.assertEqual(self.flow.phase,'stopping')

    def test_other_mode_or_owner_does_not_auto_switch(self):
        for mode,owner in ((10,42),(30,43)):
            self.owned();self.s.uiMode=mode;self.s.udiOwnerSession=owner
            with self.assertRaises(RuntimeError):self.flow.press(20,self.s,42,10.)
            self.assertFalse(self.flow.busy)

    def test_faults_are_not_automatically_reset(self):
        for plc,slave in ((1,3),(0,0x203)):
            self.s.uiLaserFault=plc;self.s.uiLaserStatus=slave
            with self.assertRaises(RuntimeError):self.flow.press(20,self.s,42,10.)
            self.assertIsNone(self.flow.next_command(self.s,42,10.))

    def test_readiness_or_owner_loss_cancels_without_rearming(self):
        for issue in ('ready','owner','heartbeat','ethercat','fault','capability'):
            self.setUp();self.start_firing()
            if issue=='ready':self.s.udiFlags&=~512
            elif issue=='owner':self.s.udiOwnerSession=43
            elif issue=='heartbeat':self.s.udiFlags&=~1
            elif issue=='ethercat':self.s.uiLaserEcState=4
            elif issue=='fault':self.s.uiLaserStatus=0x203
            else:self.s.udiCapabilities=4
            self.flow.advance(self.s,42,10.31)
            self.assertFalse(self.flow.firing,issue)
            self.assertTrue(self.flow.stop_requested,issue)

    def test_power_latched_and_invalid_power_rejected(self):
        for value in (0,1,1001,-1):
            with self.assertRaises(ValueError):self.flow.press(value,self.s,42,10.)
        self.start_preparing();self.flow.press(300,self.s,42,10.1)
        self.assertEqual(self.flow.power,20)

    def test_repress_before_stop_ack_is_rejected(self):
        self.start_preparing();self.flow.release()
        with self.assertRaises(RuntimeError):self.flow.press(20,self.s,42,10.1)


class DemoPulseTests(unittest.TestCase):
    def setUp(self):
        self.now=10.;self.demo=DemoTransport(lambda:self.now);self.r=Request.new()
        self.demo.connect()
        self.frame();self.frame(1);self.frame(30);self.frame(31,uiPower=20)
        self.frame(uiFlags=0);self.frame(uiFlags=1)
        self.started=self.demo.burst_start
        self.assertIsNotNone(self.started)

    def frame(self,command=None,dt=.01,**values):
        self.now+=dt;self.r.uiMode=30
        if command is not None:
            self.r.udiCommandId+=1;self.r.uiCommand=command
        for key,value in values.items():setattr(self.r,key,value)
        self.r.udiHeartbeat+=1
        self.demo.write_request(self.r)
        return self.demo.read_status()

    def advance_to(self,elapsed):
        target=self.started+elapsed
        while target-self.now>.1:self.frame(dt=.1)
        return self.frame(dt=max(0,target-self.now))

    def test_demo_stays_active_to_five_seconds_then_requires_release(self):
        s=self.advance_to(4.999)
        self.assertTrue(s.has(10));self.assertLessEqual(s.uiPulseRemainingMs,2)
        s=self.advance_to(5.)
        self.assertFalse(s.has(10));self.assertEqual(s.uiPulseRemainingMs,0)
        self.assertFalse(self.frame(dt=.1).has(10))
        self.frame(uiFlags=0)
        self.assertTrue(self.frame(uiFlags=1).has(10))

    def test_demo_release_cancels_before_five_seconds(self):
        self.assertTrue(self.advance_to(2.).has(10))
        s=self.frame(uiFlags=0)
        self.assertFalse(s.has(10));self.assertEqual(s.uiPulseRemainingMs,0)

    def test_axis_commands_leave_other_devices_unchanged(self):
        self.frame(50)
        self.assertTrue(self.demo.powered)
        self.assertFalse(self.demo.y_powered)
        self.frame(52)
        self.assertTrue(self.demo.powered and self.demo.y_powered)
        self.frame(51)
        self.assertFalse(self.demo.powered)
        self.assertTrue(self.demo.y_powered)
        self.assertTrue(self.demo.laser_prepared)
        self.frame(32,uiFlags=0)
        self.assertFalse(self.demo.laser_prepared)
        self.assertTrue(self.demo.y_powered)
        self.frame(53)
        self.assertFalse(self.demo.y_powered)

    def test_demo_lost_heartbeat_stops_early(self):
        self.assertTrue(self.advance_to(1.).has(10))
        self.now+=.501;s=self.demo.read_status()
        self.assertFalse(s.has(1));self.assertFalse(s.has(10))
        self.assertEqual(s.uiPulseRemainingMs,0)


class RecordingDemo(DemoTransport):
    def __init__(self):
        super().__init__();self.frames=[];self.suppress_prepare_ack=False
        self.refuse_prepare=False;self.hide_ready=False

    def write_request(self,r):
        self.frames.append((time.monotonic(),r.copy()))
        super().write_request(r)
        if self.refuse_prepare and r.uiCommand==31:
            self.state.uiResult=300;self.laser_prepared=False

    def read_status(self):
        s=super().read_status()
        if self.suppress_prepare_ack and self.request.uiCommand==31:s.udiAckCommand=0
        if self.hide_ready:s.udiFlags&=~512
        return s


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.demo=RecordingDemo();self.controller=Controller()
        self.patch=patch('ifov_console.demo.DemoTransport',return_value=self.demo);self.patch.start()
        self.controller.connect('demo')
        self.wait(lambda:self.controller.status is not None and self.controller.status.has(0))
        time.sleep(.12)

    def tearDown(self):
        self.controller.disconnect();self.controller.thread.join(2);self.patch.stop()
        self.assertFalse(self.controller.thread.is_alive())

    def wait(self,condition,timeout=3):
        until=time.monotonic()+timeout
        while time.monotonic()<until:
            if condition():return
            time.sleep(.002)
        self.fail('Timed out waiting for simulated worker')

    def test_full_press_auto_prepares_one_pulse_and_stops(self):
        self.controller.begin_laser_hold(20)
        self.wait(lambda:self.controller.laser_hold_state()[0]=='spent',timeout=7)
        frames=list(self.demo.frames)
        firing=[(t,r) for t,r in frames if r.uiFlags&1]
        self.assertTrue(firing)
        commands=[]
        for _,r in frames:
            if r.uiCommand and (r.udiCommandId,r.uiCommand) not in commands:
                commands.append((r.udiCommandId,r.uiCommand))
        self.assertEqual([c for _,c in commands],[1,30,31,32])
        stop=next(t for t,r in frames if t>firing[0][0] and r.uiCommand==32)
        self.assertGreaterEqual(stop-firing[0][0],4.8)
        self.assertLess(stop-firing[0][0],5.2) # Host scheduling; PLC owns the 5 s limit.
        self.controller.begin_laser_hold(50);time.sleep(.12)
        self.assertEqual(sum(bool(r.uiFlags&1) for _,r in self.demo.frames),len(firing))
        self.controller.release_laser_hold();self.wait(lambda:self.controller.laser_hold_state()[0]=='idle')
        self.controller.begin_laser_hold(30)
        self.wait(lambda:self.controller.laser_hold_state()[0]=='spent',timeout=7)
        self.assertTrue(any(r.uiPower==30 and r.uiFlags&1 for _,r in self.demo.frames))

    def test_release_stops_active_request_before_five_seconds(self):
        self.controller.begin_laser_hold(20)
        self.wait(lambda:any(r.uiFlags&1 for _,r in self.demo.frames))
        time.sleep(.15)
        self.assertEqual(self.controller.laser_hold_state()[0],'firing')
        released=time.monotonic();self.controller.release_laser_hold()
        self.wait(lambda:self.controller.laser_hold_state()[0]=='idle')
        stop=next(t for t,r in self.demo.frames if t>=released and r.uiCommand==32)
        self.assertLess(stop-released,.3)
        self.assertEqual(self.demo.frames[-1][1].uiFlags,0)

    def test_release_cancels_unacknowledged_prepare(self):
        self.demo.suppress_prepare_ack=True
        self.controller.begin_laser_hold(20)
        self.wait(lambda:any(r.uiCommand==31 for _,r in self.demo.frames))
        self.controller.release_laser_hold();self.demo.suppress_prepare_ack=False
        self.wait(lambda:self.controller.laser_hold_state()[0]=='idle')
        self.assertFalse(any(r.uiFlags&1 for _,r in self.demo.frames))
        self.assertTrue(any(r.uiCommand==32 for _,r in self.demo.frames))
        self.assertEqual(self.demo.frames[-1][1].uiFlags,0)

    def test_plc_rejection_never_emits_or_retries(self):
        self.demo.refuse_prepare=True
        self.controller.begin_laser_hold(20)
        self.wait(lambda:self.controller.laser_hold_state()[0]=='spent')
        self.assertFalse(any(r.uiFlags&1 for _,r in self.demo.frames))
        ids={r.udiCommandId for _,r in self.demo.frames if r.uiCommand==31}
        self.assertEqual(len(ids),1)

    def test_disconnect_during_prepare_drops_request(self):
        self.demo.hide_ready=True
        self.controller.begin_laser_hold(20)
        self.wait(lambda:self.controller.laser_hold_state()[0]=='wait_ready')
        self.controller.disconnect();self.controller.thread.join(2)
        self.assertFalse(any(r.uiFlags&1 for _,r in self.demo.frames))
        self.assertEqual(self.demo.frames[-1][1].uiCommand,3)


if __name__=='__main__':unittest.main()

"""Execute the real scalar ST, including cancellation and live power updates.

FirmwarePeer supplies protocol replies only; these are not electrical tests.
"""
from pathlib import Path
import importlib.util
import sys
import unittest

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
spec=importlib.util.spec_from_file_location('ifov_manual_st',BASE/'tests'/'st_runner.py')
runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)


class TimedPulseTests(unittest.TestCase):
    def setUp(self):
        self.fb=runner.ScalarST(str(BASE/'plc'/'POU'/'FB_IFOV_TestPulse.st'))
        self.now=100000000
        self.inputs=dict(xEnabled=True,xReady=True,xHold=False,xStart=False,xStop=False,udiDurationMs=100)
        self.scan();self.scan()

    def scan(self,dt=10000,**values):
        self.now+=dt;self.inputs.update(values)
        return self.fb.scan(**self.inputs,ulNow100ns=self.now)

    def test_selected_durations_end_without_held_button(self):
        for duration in (10,137,2000,60000):
            self.setUp()
            result=self.scan(xStart=True,udiDurationMs=duration)
            self.assertTrue(result['xRequest'])
            self.assertEqual(result['ulRemaining100ns'],duration*10000)
            self.assertEqual(result['uiDurationMs'],duration)
            # Sample exactly the selected deadline with 1 ms task calls.
            for _ in range(duration-1):
                result=self.scan(xStart=False)
                self.assertTrue(result['xRequest'])
            result=self.scan()
            self.assertFalse(result['xRequest']);self.assertEqual(result['uiState'],20)
            self.assertEqual(result['ulRemaining100ns'],0)

    def test_parameter_changes_do_not_extend_the_running_window(self):
        self.scan(xStart=True,udiDurationMs=40)
        for _ in range(39):self.scan(xStart=False,udiDurationMs=60000)
        result=self.scan()
        self.assertFalse(result['xRequest']);self.assertEqual(result['uiDurationMs'],40)

    def test_held_start_does_not_retrigger_after_completion(self):
        self.scan(xStart=True,udiDurationMs=10)
        for _ in range(50):result=self.scan()
        self.assertFalse(result['xRequest'])
        self.scan(xStart=False)
        self.assertTrue(self.scan(xStart=True)['xRequest'])

    def test_disable_stop_clock_or_ready_loss_cancel_without_restart(self):
        cases=[dict(xEnabled=False),dict(xReady=False),dict(xStop=True),dict(dt=30000),dict(dt=0),dict(dt=-10000)]
        for values in cases:
            self.setUp();self.scan(xStart=True,udiDurationMs=1000)
            result=self.scan(**values)
            self.assertFalse(result['xRequest']);self.assertEqual(result['uiState'],30)
            result=self.scan(xEnabled=True,xReady=True,xStop=False)
            self.assertFalse(result['xRequest'])

    def test_start_seen_before_ready_is_not_replayed(self):
        self.assertFalse(self.scan(xReady=False,xStart=True)['xRequest'])
        self.assertFalse(self.scan(xReady=True)['xRequest'])

    def test_invalid_durations_never_emit(self):
        for duration in (0,1,9,60001,0xffffffff):
            self.setUp()
            result=self.scan(xStart=True,udiDurationMs=duration)
            self.assertFalse(result['xRequest']);self.assertEqual(result['uiState'],90)


class ManualLaserPowerTests(unittest.TestCase):
    def setUp(self):
        self.fb=runner.ScalarST(str(BASE/'plc'/'POU'/'FB_IFOV_LaserStream.st'))
        self.peer=runner.FirmwarePeer();self.command=(0,0,0,0);self.now=100000000
        self.inputs=dict(xIoValid=True,xPermit=True,xHeartbeatProtectionVerified=True,xLivePower=True,
                         xPrepare=False,xRequest=False,xReset=False,xStop=False,uiPowerSet=100,uiSegmentSet=1)
        self.until(lambda r:r['uiState']==10)
        self.scan(xReset=True);self.scan(xReset=False)
        self.until(lambda r:r['uiState']==40)

    def scan(self,**values):
        self.now+=10000;self.inputs.update(values)
        feedback=self.peer.consume(self.command,self.now)
        result=self.fb.scan(**self.inputs,**feedback,ulNow100ns=self.now)
        self.command=tuple(result[key] for key in ('uiDuty','uiSegment','uiSequence','uiFlags'))
        return result

    def until(self,condition,**values):
        for _ in range(1000):
            result=self.scan(**values)
            if condition(result):return result
        self.fail('Laser state failed to progress: '+str(result))

    def test_live_power_changes_reach_pdo_without_restarting_mo(self):
        self.until(lambda r:r['xReady'],xPrepare=True)
        self.assertEqual(self.scan(xRequest=True)['uiDuty'],100)
        r=self.scan(uiPowerSet=400)
        self.assertEqual((r['uiDuty'],r['uiFlags'],r['uiState']),(400,0x0301,60))
        r=self.scan(uiPowerSet=0,xRequest=False)
        self.assertEqual((r['uiDuty'],r['uiFlags'],r['uiState']),(0,0x0200,60))
        r=self.scan(uiPowerSet=250,xRequest=True)
        self.assertEqual((r['uiDuty'],r['uiFlags'],r['uiState']),(250,0x0301,60))

    def test_manual_mo_can_prepare_with_zero_power(self):
        r=self.until(lambda r:r['xReady'],xPrepare=True,uiPowerSet=0)
        self.assertEqual((r['uiDuty'],r['uiFlags']),(0,0x0200))

    def test_trajectory_mode_retains_its_latched_power(self):
        self.until(lambda r:r['xReady'],xLivePower=False,xPrepare=True,uiPowerSet=100)
        self.scan(xRequest=True)
        r=self.scan(uiPowerSet=500)
        self.assertEqual(r['uiDuty'],100)

    def test_full_stop_clears_mark_and_run(self):
        self.until(lambda r:r['xReady'],xPrepare=True)
        self.scan(xRequest=True)
        r=self.scan(xStop=True,xPrepare=False,xRequest=False)
        self.assertEqual((r['uiFlags'],r['uiDuty'],r['uiSegment']),(0,0,0))


if __name__=='__main__':unittest.main(verbosity=2)

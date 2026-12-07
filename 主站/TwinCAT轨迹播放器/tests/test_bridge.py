from dataclasses import replace
from collections import deque
import csv
import ctypes
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE.parents[1]
sys.path.insert(0, str(BASE/'tools'))
sys.path.insert(0, str(BASE))
from job_format import Job, JobPoint, HEADER, POINT, MAGIC, MAX_POINTS, prepare_file
from tests.st_runner import ScalarST, FirmwarePeer

SAMPLE = BASE/'examples'/'sample.ifov'


class LaserRig:
    def __init__(self, delay=0, initial_sequence=0):
        self.fb = ScalarST('FB_IFOV_LaserStream.st')
        self.fb.values['uiSequence'] = initial_sequence
        self.peer = FirmwarePeer()
        self.command = (0, 0, initial_sequence, 0)
        self.now = 100000000
        self.queue = deque()
        self.delay = delay
        self.inputs = dict(xIoValid=True, xPermit=True,
                           xPrepare=False, xRequest=False, xReset=False, xStop=False,
                           uiPowerSet=100, uiSegmentSet=0)
        self.last = self.fb.values.copy()

    def scan(self, dt=10000, feedback_patch=None, **inputs):
        self.now += dt
        self.inputs.update(inputs)
        self.queue.append(self.peer.consume(self.command, self.now))
        if len(self.queue) > self.delay:
            self.feedback = self.queue.popleft()
        feedback = getattr(self, 'feedback', dict(uiStatus=3, uiAck=0, uiCounter=0)).copy()
        if feedback_patch:
            feedback.update(feedback_patch)
        self.last = self.fb.scan(**self.inputs, **feedback, ulNow100ns=self.now)
        self.command = tuple(self.last[key] for key in ('uiDuty', 'uiSegment', 'uiSequence', 'uiFlags'))
        assert self.last['uiFlags'] in (0, 0x8000, 0x0200, 0x0301), self.last
        if not self.inputs['xIoValid'] or not self.inputs['xPermit'] or self.inputs['xStop']:
            assert self.last['uiFlags'] & 0x0300 == 0
        return self.last

    def until(self, condition, limit=1000, **inputs):
        for _ in range(limit):
            result = self.scan(**inputs)
            if condition(result):
                return result
        raise AssertionError(f'Laser timeout state={self.last["uiState"]}, fault={self.last["uiFault"]}')

    def ready(self):
        self.until(lambda v: v['uiState'] == 10)
        self.scan(xReset=True)
        self.scan(xReset=False)
        self.until(lambda v: v['uiState'] == 40 and v['xOffConfirmed'])
        return self


class JointRig:
    """Independent device replies around actual scalar coordinator/player ST.

    Native NC motion and file blocks are not emulated as real libraries.
    """
    def __init__(self, job, laser_mode=True, delay=0):
        self.job = job
        self.coordinator = ScalarST('FB_IFOV_Coordinator.st')
        self.player = ScalarST('FB_IFOV_Player.st')
        self.laser = LaserRig(delay).ready()
        self.now = self.laser.now
        self.c = self.coordinator.values.copy()
        self.p = self.player.values.copy()
        self.rows, self.requests = [], []
        self.laser_mode = laser_mode
        self.inputs = dict(xStart=False, xStop=False, xReset=False, xJobReady=True, xWriterBusy=False,
                           xPreflightOk=True, xConfigurationVerified=True, xMotionPermit=True,
                           xBusQualified=True, xGalvoQualified=True, xAxisPowered=True, xAxisError=False,
                           xAxisAtStart=True, xAxisStandstill=True, xExternalEnabled=False, xNcError=False,
                           xLaserMode=laser_mode, xLaserPermit=True, xLaserReady=False,
                           xLaserOff=True, xLaserFault=False, xPlayerDone=False, xPlayerFault=False,
                           xPointOk=True, xFollowingOk=True)

    def scan(self, **changes):
        self.now += 10000
        self.inputs.update(changes)
        self.inputs.update(xExternalEnabled=self.c['xExternalRequest'],
                           xLaserReady=self.laser.last['xReady'], xLaserOff=self.laser.last['xOffConfirmed'],
                           xLaserFault=bool(self.laser.last['uiFault']),
                           xPlayerDone=self.p['xDone'], xPlayerFault=self.p['xFault'])
        self.c = self.coordinator.scan(**self.inputs, ulNow100ns=self.now)
        self.p = self.player.scan(xStart=self.c['xPlaybackStart'], xStep=self.c['xPlaybackStep'],
                                 xAbort=self.c['xPlaybackAbort'],
                                 xReset=self.inputs['xReset'] or self.c['uiState'] in (20, 30),
                                 xLoaded=self.inputs['xJobReady'], xWriterBusy=self.inputs['xWriterBusy'],
                                 udiJobId=self.job.job_id, udiCount=len(self.job.points), udiCycleUs=self.job.cycle_us)
        point = self.job.points[self.p['udiCurrent']]
        laser = self.laser.scan(xPrepare=self.c['xLaserPrepare'],
                                xRequest=self.c['xLaserPrepare'] and self.p['xPointReady'] and bool(point.laser),
                                uiSegmentSet=point.segment, xStop=self.inputs['xStop'])
        if self.p['xPointReady']:
            self.rows.append(point.source_index)
            self.requests.append(int(bool(laser['uiFlags'] & 0x0100)))
        return self.c

    def start(self):
        self.scan(xStart=True)
        self.scan(xStart=False)
        return self

    def until(self, condition, count=20000):
        for _ in range(count):
            result = self.scan()
            if condition(result):
                return result
        raise AssertionError(f'Joint timeout state={self.c["uiState"]} fault={self.c["uiFault"]}, laser={self.laser.last["uiState"]}/{self.laser.last["uiFault"]}')


class JobFormatTests(unittest.TestCase):
    def test_wire_sizes_and_little_endian_layout(self):
        self.assertEqual((HEADER.size, POINT.size), (32, 48))
        data = Job.unpack(SAMPLE.read_bytes()).pack()
        self.assertEqual(data[:4], b'IFOV')
        self.assertEqual(struct.unpack_from('<I', data, 12)[0], 7155)
        values = POINT.unpack_from(data, 32+3000*48)
        self.assertAlmostEqual(values[0], 48.8715546987187)
        self.assertEqual(values[-1], 3000)
        self.assertEqual(values[-3], 1)

    def test_default_csv_roundtrip(self):
        job = Job.unpack(SAMPLE.read_bytes())
        self.assertEqual(len(job.points), 7155)
        self.assertEqual(sum(p.laser for p in job.points), 5143)
        self.assertEqual(max(p.segment for p in job.points), 11)
        self.assertEqual(job.pack(), SAMPLE.read_bytes())

    def test_crc_detects_any_payload_change(self):
        data = bytearray(SAMPLE.read_bytes())
        data[100] ^= 1
        with self.assertRaisesRegex(ValueError, 'CRC32'):
            Job.unpack(data)

    def test_reject_truncation_trailer_and_wrong_format(self):
        raw = SAMPLE.read_bytes()
        for data in (raw[:20], raw[:-1], raw+b'x', b'BAD!'+raw[4:]):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                Job.unpack(data)

    def test_reject_nan_even_with_recalculated_crc(self):
        data = bytearray(SAMPLE.read_bytes())
        struct.pack_into('<d', data, 32, float('nan'))
        struct.pack_into('<I', data, 24, zlib.crc32(data[32:]) & 0xffffffff)
        with self.assertRaisesRegex(ValueError, '非有限'):
            Job.unpack(data)

    def test_reject_other_period_invalid_flag_and_first_laser(self):
        job = Job.unpack(SAMPLE.read_bytes())
        with self.assertRaises(ValueError):
            replace(job, cycle_us=2000).pack()
        for point in (replace(job.points[0], valid=0), replace(job.points[0], laser=1, segment=1)):
            with self.assertRaises(ValueError):
                replace(job, points=[point]+job.points[1:]).pack()

    def test_bad_csv_sequence_or_permission_is_not_silently_dropped(self):
        rows = ['cycle_index,time_us,cycle_us,axis_x_mm,axis_vx_mm_s,axis_ax_mm_s2,galvo_x_mm,galvo_y_mm,laser_request,laser_on,valid',
                '0,0,1000,0,0,0,0,0,0,0,1', '1,1000,1000,1,0,0,0,0,0,0,1']
        for replacement in ('1,999,1000,1,0,0,0,0,0,0,1', '1,1000,1000,1,0,0,0,0,0,1,1', '1,1000,1000,1,0,0,0,0,0,0,0'):
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp)/'input.csv';path.write_text('\n'.join(rows[:2]+[replacement]), encoding='utf-8')
                with self.assertRaises(ValueError): Job.from_csv(path)


class PlayerSourceTests(unittest.TestCase):
    def make_player(self):
        vm = ScalarST('FB_IFOV_Player.st')
        inputs = dict(xStart=False, xStep=True, xAbort=False, xReset=False,
                      xLoaded=True, xWriterBusy=False, udiJobId=123, udiCount=4, udiCycleUs=1000)
        return vm, inputs

    def test_exact_row_order_zero_to_last_no_duplicate(self):
        vm, inputs = self.make_player()
        result = vm.scan(**(inputs|dict(xStart=True)))
        emitted = [result['udiCurrent']]
        for _ in range(7):
            result = vm.scan(**inputs)
            if result['xPointReady']: emitted.append(result['udiCurrent'])
        self.assertEqual(emitted, [0, 1, 2, 3])
        self.assertTrue(result['xDone'])

    def test_abort_wins_and_requires_new_start_edge(self):
        vm, inputs = self.make_player()
        result = vm.scan(**(inputs|dict(xStart=True, xAbort=True)))
        self.assertFalse(result['xPointReady'])
        result = vm.scan(**(inputs|dict(xStart=True)))
        self.assertFalse(result['xPointReady'])

    def test_writer_or_job_change_trips_before_row_output(self):
        for change in (dict(xWriterBusy=True), dict(udiJobId=999), dict(udiCycleUs=2000), dict(udiCount=5)):
            vm, inputs = self.make_player();vm.scan(**(inputs|dict(xStart=True)))
            result = vm.scan(**(inputs|change))
            self.assertTrue(result['xFault'])
            self.assertFalse(result['xPointReady'])

    def test_pause_does_not_skip_points(self):
        vm, inputs = self.make_player();vm.scan(**(inputs|dict(xStart=True)))
        for _ in range(5):
            result=vm.scan(**(inputs|dict(xStep=False)))
            self.assertFalse(result['xPointReady'])
        self.assertEqual(vm.scan(**inputs)['udiCurrent'], 1)


class LaserSourceTests(unittest.TestCase):
    def test_reset_prepare_pointwise_mark_blank_and_confirm_off(self):
        rig=LaserRig().ready()
        rig.until(lambda v:v['xReady'], xPrepare=True)
        for request in (True, True, False, True, False, False):
            out=rig.scan(xRequest=request, uiSegmentSet=1 if request else 0)
            self.assertEqual(bool(out['uiFlags'] & 0x0100), request)
        rig.scan(xPrepare=False, xRequest=False)
        rig.until(lambda v:v['xOffConfirmed'])
        self.assertEqual(rig.last['uiFlags'], 0)

    def test_missing_permit_and_power_zero_cannot_emit(self):
        rig=LaserRig().ready()
        for _ in range(80):
            out=rig.scan(xPrepare=True,xRequest=True,uiSegmentSet=1,xPermit=False)
            self.assertFalse(out['uiFlags'] & 0x0300)
        rig=LaserRig().ready()
        out=rig.scan(xPrepare=True,uiPowerSet=0)
        self.assertEqual(out['uiState'],90)
        self.assertFalse(out['uiFlags'] & 0x0300)

    def test_revoking_permit_during_mark_forces_off_in_same_scan(self):
        rig=LaserRig().ready()
        rig.until(lambda v:v['xReady'], xPrepare=True)
        self.assertEqual(rig.scan(xRequest=True,uiSegmentSet=1)['uiFlags'],0x0301)
        out=rig.scan(xPermit=False)
        self.assertEqual((out['uiDuty'],out['uiSegment'],out['uiFlags']),(0,0,0))

    def test_feedback_freeze_and_link_loss_force_off(self):
        for mode in ('freeze','link'):
            rig=LaserRig().ready();rig.until(lambda v:v['xReady'],xPrepare=True)
            for _ in range(4):rig.scan(xRequest=True,uiSegmentSet=1)
            frozen=dict(uiStatus=31,uiAck=rig.last['uiSequence'],uiCounter=100)
            for _ in range(8):
                out=rig.scan(feedback_patch=frozen if mode=='freeze' else None,xIoValid=mode!='link')
            self.assertEqual(out['uiState'],90)
            self.assertEqual(out['uiFlags'],0)

    def test_sequence_wrap_and_two_frame_lag(self):
        # Begin close to the boundary before any frames are exchanged. Changing
        # the sequence in a running session would correctly invalidate old ACKs.
        rig=LaserRig(delay=2, initial_sequence=65530).ready()
        self.assertFalse(rig.last['uiFault'])
        rig.until(lambda v:v['xReady'],xPrepare=True)
        for _ in range(8):rig.scan(xRequest=True,uiSegmentSet=1)
        self.assertFalse(rig.last['uiFault'])
        self.assertEqual(rig.last['uiFlags'],0x0301)
        self.assertLess(rig.last['uiSequence'],200)


class GalvoSourceTests(unittest.TestCase):
    def make_link(self):
        vm=ScalarST('FB_IFOV_GalvoLink.st')
        return vm, dict(xIoValid=True,xEnabled=False,uiStatus=0,uiAck=0,
                        uiCounter=0,uiPreviousSent=0,ulNow100ns=100000000)

    def scan(self,vm,inputs,**changes):
        inputs['ulNow100ns']+=10000
        inputs['uiPreviousSent']=(inputs['uiPreviousSent']+1)%65536
        inputs['uiAck']=inputs['uiPreviousSent']
        inputs.update(changes)
        return vm.scan(**inputs)

    def test_qualifies_with_idle_frame_counter_and_sequence_wrap(self):
        vm,inputs=self.make_link()
        inputs['uiPreviousSent']=65520
        for _ in range(60):out=self.scan(vm,inputs)
        self.assertTrue(out['xQualified'])
        self.assertFalse(out['xFault'])
        self.assertLess(inputs['uiPreviousSent'],100)

    def test_stale_flag_and_stopped_ack_trip_before_enable(self):
        for mode in ('stale','ack'):
            vm,inputs=self.make_link()
            for _ in range(60):self.scan(vm,inputs)
            fixed=inputs['uiAck']
            for _ in range(8):
                out=self.scan(vm,inputs,xEnabled=True,uiStatus=2 if mode=='stale' else 0,
                              uiAck=fixed if mode=='ack' else (inputs['uiPreviousSent']+1)%65536)
            self.assertTrue(out['xFault'])
            self.assertFalse(out['xQualified'])

    def test_enabled_frame_counter_must_progress(self):
        vm,inputs=self.make_link()
        for _ in range(60):self.scan(vm,inputs)
        for _ in range(252):out=self.scan(vm,inputs,xEnabled=True)
        self.assertTrue(out['xFault'])
        for _ in range(60):
            out=self.scan(vm,inputs,uiCounter=(inputs['uiCounter']+1)%65536)
        self.assertTrue(out['xQualified'])


class CoordinatorSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.job=Job.unpack(SAMPLE.read_bytes())

    def test_full_7155_point_joint_playback_and_common_index(self):
        rig=JointRig(self.job).start()
        result=rig.until(lambda v:v['xDone'])
        self.assertEqual(rig.rows,list(range(7155)))
        self.assertEqual(rig.requests,[p.laser for p in self.job.points])
        self.assertEqual(sum(rig.requests),5143)
        self.assertEqual(result['uiFault'],0)
        self.assertTrue(rig.laser.last['xOffConfirmed'])

    def test_offline_loading_does_not_authorize_machine_start(self):
        vm=ScalarST('FB_IFOV_Coordinator.st')
        out=vm.scan(ulNow100ns=100000000)
        self.assertTrue(out['xLoadAllowed'])
        self.assertFalse(out['xPreposition'] or out['xExternalRequest'] or out['xLaserPrepare'])
        out=vm.scan(ulNow100ns=100010000,xStart=True,xJobReady=True,xPreflightOk=True)
        self.assertEqual(out['uiState'],90)
        self.assertFalse(out['xLoadAllowed'])
        self.assertFalse(out['xPlaybackStart'] or out['xPreposition'] or out['xLaserPrepare'])

    def test_motion_only_never_emits_despite_planned_ones(self):
        small=replace(self.job,points=self.job.points[:300]+[replace(self.job.points[300],laser=0,segment=0,axis_vel=0,source_index=300)])
        rig=JointRig(small,laser_mode=False).start()
        rig.until(lambda v:v['xDone'])
        self.assertTrue(any(p.laser for p in small.points))
        self.assertFalse(any(rig.requests))

    def test_stop_aborts_and_does_not_restart(self):
        rig=JointRig(self.job).start();rig.until(lambda v:v['uiState']==40)
        for _ in range(20):rig.scan()
        rig.scan(xStop=True);rig.scan(xStop=False)
        rig.until(lambda v:v['xAborted'])
        count=len(rig.rows)
        for _ in range(20):rig.scan()
        self.assertEqual(len(rig.rows),count)
        self.assertFalse(rig.c['xDone'])

    def test_faults_stop_playback_and_latch(self):
        for failure in (dict(xBusQualified=False),dict(xMotionPermit=False),dict(xPointOk=False),
                        dict(xFollowingOk=False),dict(xLaserPermit=False)):
            rig=JointRig(self.job).start();rig.until(lambda v:v['uiState']==40)
            out=rig.scan(**failure)
            self.assertEqual(out['uiState'],90)
            self.assertFalse(out['xPlaybackStep'])
            self.assertTrue(out['xStopAxis'])
            self.assertFalse(out['xLaserPrepare'])


class ImportObjectTests(unittest.TestCase):
    def test_imports_roundtrip_actual_st_sources(self):
        manifest=json.loads((BASE/'source_manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['twincat_compiled'],manifest.get('native_evidence',{}).get('verified',False))
        self.assertFalse(manifest['hardware_activated'])
        for name,digest in manifest['sha256'].items():
            self.assertEqual(hashlib.sha256((BASE/name).read_bytes()).hexdigest(),digest,name)
        for file in (BASE/'import').rglob('*.Tc*'):
            root=ET.parse(file).getroot()
            self.assertEqual(root.tag,'TcPlcObject')
            self.assertTrue(list(root)[0].findtext('Declaration'))
        self.assertEqual(manifest['objects'],13)


if __name__=='__main__': unittest.main(verbosity=2)

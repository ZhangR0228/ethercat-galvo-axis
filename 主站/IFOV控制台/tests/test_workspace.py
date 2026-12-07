from pathlib import Path
import ctypes as C
import math
import sys
import tempfile
import unittest

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE));sys.path.insert(0,str(Path(__file__).parent))
from ifov_console.workspace import Field,work_point,save_profile,load_profile,ANCHORS
from ifov_console.protocol import Request,Status,VERSION
from ifov_console.demo import DemoTransport
from ifov_console.selftest import Clock
from workspace_st_runner import WorkspaceST
from test_console import GateRig


class WorkspaceSourceTests(unittest.TestCase):
    def setUp(self):
        self.fb=WorkspaceST(BASE/'plc/POU/FB_IFOV_Workspace.st')
        self.inputs=dict(xCommand=False,xCanEdit=True,xReferenceLost=False,xReadyToCapture=True,uiCommand=0,
            lrAxisActual=120.,lrGalvoActualX=3.,lrGalvoActualY=-2.,
            lrReachXMin=-25.,lrReachXMax=525.,lrReachYMin=-25.,lrReachYMax=25.,
            lrRequestedXMin=0.,lrRequestedYMin=-10.,lrRequestedXMax=200.,lrRequestedYMax=10.)
        self.command(53);self.inputs['xCommand']=False
    def scan(self,**values):
        self.inputs.update(values);return self.fb.scan(**self.inputs)
    def command(self,c,**values):return self.scan(xCommand=True,uiCommand=c,**values)
    def test_capture_records_existing_positions_and_invalidates_old_field(self):
        r=self.command(50)
        self.assertEqual((r['lrAxisOrigin'],r['lrGalvoOriginX'],r['lrGalvoOriginY']),(120,3,-2))
        self.assertTrue(r['xOriginValid']);self.assertFalse(r['xFieldValid'])
        self.assertTrue(self.command(51)['xFieldValid'])
        r=self.command(50,lrAxisActual=125)
        self.assertEqual(r['udiRevision'],4);self.assertFalse(r['xFieldValid'])
    def test_busy_or_unsettled_capture_rejected_without_changing_origin(self):
        r=self.command(50,xCanEdit=False);self.assertEqual(r['uiResult'],500);self.assertFalse(r['xOriginValid'])
        r=self.command(50,xCanEdit=True,xReadyToCapture=False);self.assertEqual(r['uiResult'],501)
        self.assertEqual(r['udiRevision'],1)
    def test_field_requires_origin_and_fits_combined_axis_and_galvo_envelope(self):
        self.assertEqual(self.command(51)['uiResult'],502)
        self.command(50);r=self.command(51)
        self.assertTrue(r['xFieldValid']);self.assertEqual(r['lrXMax'],200)
        # A 200 mm workpiece is valid even though this scanner is only 50 mm wide.
        self.assertGreater(r['lrXMax']-r['lrXMin'],50)
        revision=r['udiRevision']
        r=self.command(51,lrRequestedXMax=403)
        self.assertEqual(r['uiResult'],504);self.assertEqual(r['udiRevision'],revision)
        self.assertTrue(r['xFieldValid']);self.assertEqual(r['lrXMax'],200)
    def test_invalid_nonfinite_zero_area_or_excluded_origin_rejected(self):
        self.command(50)
        for changes in (dict(lrRequestedXMax=0),dict(lrRequestedYMax=-10),dict(lrRequestedXMin=1),dict(lrRequestedXMax=math.nan),dict(lrRequestedYMin=-math.inf)):
            previous=self.inputs.copy();r=self.command(51,**changes)
            self.assertEqual(r['uiResult'],503);self.assertFalse(r['xFieldValid']);self.inputs=previous
    def test_apply_rejects_current_point_outside_new_field(self):
        self.command(50)
        r=self.command(51,lrAxisActual=350)
        self.assertEqual(r['uiResult'],505);self.assertFalse(r['xFieldValid'])
    def test_reference_loss_clear_and_revision_wrap(self):
        self.command(50);self.command(51)
        r=self.scan(xCommand=False,xReferenceLost=True)
        self.assertFalse(r['xOriginValid']);self.assertFalse(r['xFieldValid']);self.assertTrue(r['xChanged'])
        self.assertFalse(self.scan()['xChanged'])
        self.scan(xReferenceLost=False);self.command(50)
        self.fb.values['udiRevision']=0xffffffff
        self.assertEqual(self.command(52)['udiRevision'],1)
    def test_actual_st_point_gate_checks_combined_x_and_boundaries(self):
        fb=WorkspaceST(BASE/'plc/POU/F_IFOV_WorkPointInside.st')
        bounds=dict(lrXMin=0,lrYMin=-10,lrXMax=200,lrYMax=10)
        for x,y,expected in [(0,0,True),(200,10,True),(201,0,False),(100,-11,False),(math.nan,0,False)]:
            self.assertEqual(fb.scan(**bounds,lrX=x,lrY=y)['F_IFOV_WorkPointInside'],expected)
    def test_setup_mode_allows_motion_and_teaching_but_rejects_laser_commands(self):
        rig=GateRig();self.assertTrue(rig.command(1,50)['xOwned'])
        for c in (10,13,14,15,20,21,22,50,51,52,53):self.assertTrue(rig.command(c,50)['xCommandPulse'])
        for c in (30,31,33,34,42):self.assertEqual(rig.command(c,50)['uiReject'],6)
    def test_directions_must_be_confirmed_and_invalid_signs_are_rejected(self):
        self.fb.values['xDirectionsVerified']=False
        self.assertEqual(self.command(50)['uiResult'],509)
        self.assertEqual(self.command(53,iRequestedAxisDirection=0)['uiResult'],509)
        self.assertFalse(self.fb.values['xDirectionsVerified'])
    def test_negative_directions_transform_reachable_range_and_current_point(self):
        self.command(53,iRequestedAxisDirection=-1,iRequestedGalvoDirectionX=1,iRequestedGalvoDirectionY=-1)
        self.command(50)
        r=self.command(51,lrReachXMin=-525,lrReachXMax=25,lrRequestedXMax=100,lrRequestedYMin=0,lrRequestedYMax=20)
        self.assertEqual(r['uiResult'],0);self.assertTrue(r['xFieldValid'])
        # A +2 calibrated Y move becomes a negative work Y and cannot fit [0,20].
        self.assertEqual(self.command(51,lrGalvoActualY=0)['uiResult'],505)
    def test_direction_change_or_calibration_change_invalidates_old_origin(self):
        self.command(50);self.command(51)
        r=self.command(53,iRequestedGalvoDirectionX=-1)
        self.assertTrue(r['xDirectionsVerified']);self.assertFalse(r['xOriginValid']);self.assertFalse(r['xFieldValid'])
        self.command(50)
        r=self.scan(xCommand=False,xDirectionReferenceLost=True)
        self.assertFalse(r['xDirectionsVerified']);self.assertFalse(r['xOriginValid'])


class FieldAndProfileTests(unittest.TestCase):
    def test_field_anchors_and_negative_teach_corner(self):
        self.assertEqual(Field.from_size(200,20),Field(0,-10,200,10))
        self.assertEqual(Field.from_size(200,20,ANCHORS[1]),Field(0,0,200,20))
        self.assertEqual(Field.from_size(200,20,ANCHORS[2]),Field(-100,-10,100,10))
        self.assertEqual(Field.from_corner(-50,20),Field(-50,0,0,20))
        for x,y in [(0,10),(10,0)]:
            with self.assertRaises(ValueError):Field.from_corner(x,y)
    def test_global_point_subtracts_origins_once(self):
        self.assertEqual(work_point(130,8,4,120,3,-2),(15,6))
        self.assertEqual(work_point(130,8,4,120,3,-2,(-1,1,-1)),(-5,-6))
    def test_profile_only_restores_field_not_stale_machine_origin(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'workspace.json';field=Field(0,-10,200,10)
            save_profile(path,field,ANCHORS[0],dict(axis=120,galvo_x=3,galvo_y=-2),dict(kind='ads'))
            loaded,record=load_profile(path)
            self.assertEqual(loaded,field);self.assertFalse(record['origin_restore_allowed'])
            self.assertEqual(record['origin_record']['axis'],120)
            path.write_text('{"format":"IFOV_WORKSPACE","version":1,"field_mm":{"xmin":0,"xmax":1,"ymin":0,"ymax":NaN}}')
            with self.assertRaises(ValueError):load_profile(path)


class WorkspaceDemoTests(unittest.TestCase):
    def setUp(self):
        self.clock=Clock();self.demo=DemoTransport(self.clock);self.r=Request.new()
        self.send();self.send();self.send(1,50)
    def send(self,c=None,mode=None,dt=.01,**values):
        self.clock.advance(dt);self.r.udiHeartbeat+=1
        if c is not None:self.r.udiCommandId+=1;self.r.uiCommand=c
        if mode is not None:self.r.uiMode=mode
        for k,v in values.items():setattr(self.r,k,v)
        self.demo.write_request(self.r);return self.demo.read_status()
    def establish(self):
        self.send(53)
        self.send(20,lrGalvoX=1,lrGalvoY=2);self.send(21);self.send(dt=.06)
        self.assertEqual(self.send(50).uiResult,0)
    def test_teach_work_position_and_combined_field_rejection(self):
        self.establish();s=self.send(51,lrWorkXMin=0,lrWorkYMin=-5,lrWorkXMax=10,lrWorkYMax=5)
        self.assertEqual(s.udiWorkspaceFlags&3,3)
        self.send(10);s=self.send(20,uiCoordinateFrame=1,lrGalvoX=4,lrGalvoY=0)
        self.assertEqual(s.lrWorkX,4);self.assertEqual(s.lrGalvoX,5)
        self.send(dt=.06)
        # Each component is individually under 10, but the sum would be 12.
        s=self.send(13,uiCoordinateFrame=1,lrPosition=8,lrVelocity=10)
        self.assertEqual(s.uiResult,506);self.assertEqual(s.lrAxisPos,0)
        s=self.send(13,lrPosition=6);self.assertEqual(s.uiResult,0)
        for _ in range(8):s=self.send(dt=.1)
        self.assertAlmostEqual(s.lrWorkX,10)
        old_revision=s.udiWorkspaceRevision;self.send(50)
        s=self.send();self.assertFalse(s.udiWorkspaceFlags&2);self.assertGreater(s.udiWorkspaceRevision,old_revision)
    def test_origin_does_not_move_axis_or_change_galvo_command(self):
        self.send(53)
        self.send(10);self.send(13,lrPosition=2,lrVelocity=10)
        self.send(dt=.3);self.send(20,lrGalvoX=-3,lrGalvoY=4);self.send(21);self.send(dt=.06)
        before=self.demo.read_status();after=self.send(50)
        self.assertEqual((after.lrAxisPos,after.lrGalvoX,after.lrGalvoY),(before.lrAxisPos,before.lrGalvoX,before.lrGalvoY))
        self.assertEqual((after.lrWorkX,after.lrWorkY),(0,0))
    def test_trajectory_requires_workspace_and_reteaching_invalidates_precheck(self):
        self.send(2,50);self.send(1,40)
        self.assertEqual(self.send(41).uiResult,507)
        self.send(2,40);self.send(1,50);self.establish()
        self.send(51,lrWorkXMin=0,lrWorkYMin=-5,lrWorkXMax=10,lrWorkYMax=5)
        self.demo.validated=True
        self.send(50);self.assertFalse(self.demo.validated)
    def test_work_positive_jog_moves_machine_negative_after_teaching(self):
        self.send(53,iAxisDirection=-1,iGalvoDirectionX=-1,iGalvoDirectionY=-1)
        self.send(20,lrGalvoX=0,lrGalvoY=0);self.send(21);self.send(dt=.06);self.send(50)
        self.send(51,lrWorkXMin=0,lrWorkYMin=0,lrWorkXMax=20,lrWorkYMax=10)
        self.send(10);self.send(14,uiCoordinateFrame=1,lrStep=.2,lrVelocity=2)
        s=self.send(dt=.2);self.assertAlmostEqual(s.lrAxisPos,-.2);self.assertAlmostEqual(s.lrWorkX,.2)
        s=self.send(20,lrGalvoX=1,lrGalvoY=1)
        self.assertEqual((s.lrGalvoX,s.lrGalvoY),(-1,-1));self.assertAlmostEqual(s.lrWorkX,1.2);self.assertAlmostEqual(s.lrWorkY,1)


if __name__=='__main__':unittest.main(verbosity=2)

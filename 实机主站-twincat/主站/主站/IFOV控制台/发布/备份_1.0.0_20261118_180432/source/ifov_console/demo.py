"""Presentation-only device model. It neither opens ADS nor represents hardware."""
import math
import time
from pathlib import Path
from .protocol import Request,Status,STATUS_MAGIC,VERSION,validate_request


class DemoTransport:
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self.previous=clock();self.peer=0;self.hb=0;self.changed=False;self.seen=0;self.hb_at=0;self.owner_at=0
        self.request=Request.new();self.state=Status();self.state.udiMagic=STATUS_MAGIC;self.state.uiVersion=VERSION
        self.state.lrAxisMin=-100;self.state.lrAxisMax=100;self.state.lrAxisVmax=10
        self.state.udiCapabilities=15;self.state.uiAxisEcState=self.state.uiGalvoEcState=self.state.uiLaserEcState=8
        self.powered=False;self.target=0.;self.velocity=1.;self.galvo_enabled=False;self.galvo_target_valid=False
        self.laser_prepared=False;self.laser_reset=False;self.mark_armed=False;self.hold_prev=False;self.burst_start=None
        self.loaded=False;self.validated=False;self.playing=False;self.play_start=0.;self.job=None;self.points=[]

    def connect(self):return self.read_status()
    def close(self):pass

    def stop(self):
        self.target=self.state.lrAxisPos;self.powered=False;self.galvo_enabled=False
        self.laser_prepared=False;self.mark_armed=False;self.burst_start=None;self.playing=False
        self.state.uiCoordinatorState=0;self.state.uiMode=0;self.state.udiOwnerSession=0

    def write_request(self,r):
        validate_request(r);self.advance()
        now=self.clock();s=self.state
        if r.udiSession!=self.peer:
            self.peer=r.udiSession;self.hb=r.udiHeartbeat;self.seen=r.udiCommandId;self.changed=False
        elif r.udiHeartbeat!=self.hb:
            self.hb=r.udiHeartbeat;self.hb_at=now;self.changed=True
            if s.udiOwnerSession==r.udiSession:self.owner_at=now
        new=0<((r.udiCommandId-self.seen)&0xffffffff)<0x80000000 and r.udiCommandId!=0
        self.request=r.copy()
        if not new:return
        self.seen=r.udiCommandId;s.udiAckSession=r.udiSession;s.udiAckCommand=r.udiCommandId;s.uiResult=0
        if not self.changed or now-self.hb_at>.5:s.uiResult=2;return
        c=r.uiCommand
        if c==3:self.stop();return
        if c==1:
            if s.udiOwnerSession:s.uiResult=4
            elif self.playing or abs(self.target-s.lrAxisPos)>1e-6:s.uiResult=3
            elif r.uiMode not in (10,20,30,40):s.uiResult=5
            else:
                s.udiOwnerSession=r.udiSession;s.uiMode=r.uiMode;self.owner_at=now
                self.galvo_enabled=False;self.laser_prepared=False;self.galvo_target_valid=False;self.mark_armed=False;self.hold_prev=False
            return
        if s.udiOwnerSession!=r.udiSession or s.uiMode!=r.uiMode:s.uiResult=4;return
        if c==2:self.stop();return
        if s.uiMode==10:
            if c==10:self.powered=True
            elif c==11:self.target=s.lrAxisPos;self.powered=False
            elif c==12:s.udiNcError=0
            elif c in (13,14,15):
                target=r.lrPosition if c==13 else s.lrAxisPos+(r.lrStep if c==14 else -r.lrStep)
                if not self.powered:s.uiResult=101
                elif abs(self.target-s.lrAxisPos)>1e-6:s.uiResult=103
                elif not s.lrAxisMin<=target<=s.lrAxisMax or not 0<r.lrVelocity<=s.lrAxisVmax or (c!=13 and r.lrStep<=0):s.uiResult=102
                else:self.target=target;self.velocity=r.lrVelocity
            else:s.uiResult=6
        elif s.uiMode==20:
            if c==20:
                if abs(r.lrGalvoX)>25 or abs(r.lrGalvoY)>25:s.uiResult=201
                else:s.lrGalvoX=r.lrGalvoX;s.lrGalvoY=r.lrGalvoY;self.galvo_target_valid=True
            elif c==21:
                if not self.galvo_target_valid:s.uiResult=202
                else:self.galvo_enabled=True
            elif c==22:self.galvo_enabled=False
            else:s.uiResult=6
        elif s.uiMode==30:
            if c==30:self.laser_reset=True;self.laser_prepared=False;s.uiLaserFault=0
            elif c==31:
                if not 2<=r.uiPower<=1000:s.uiResult=301
                elif not self.laser_reset or self.laser_prepared:s.uiResult=302
                else:self.laser_prepared=True;s.uiPower=r.uiPower;self.mark_armed=False;self.hold_prev=False
            elif c==32:self.laser_prepared=False;self.burst_start=None
            else:s.uiResult=6
        elif s.uiMode==40:
            if c==10:self.powered=True
            elif c==11:self.powered=False;self.playing=False
            elif c==40:
                try:
                    from .job_format import Job
                    job=Job.unpack(Path(bytes(r.sJobFile).decode('ascii')).read_bytes())
                    self.job=job;self.points=job.points;self.loaded=True;self.validated=False
                    s.udiPointCount=len(job.points);s.udiLaserPointCount=sum(p.laser for p in job.points);s.udiLoadError=0;s.udiPointIndex=0
                except Exception:s.uiResult=400;s.udiLoadError=2;self.loaded=False
            elif c==41:
                if not self.loaded:s.uiResult=401
                else:self.validated=True
            elif c==42:
                if not self.loaded or not self.validated or not self.powered:s.uiResult=401
                else:self.playing=True;self.play_start=now;s.uiCoordinatorState=40
            elif c==43:s.uiCoordinatorFault=0;s.uiLaserFault=0;self.laser_reset=True
            else:s.uiResult=6

    def advance(self):
        now=self.clock();dt=max(0,min(now-self.previous,.5));self.previous=now;s=self.state
        if s.udiOwnerSession and now-self.owner_at>.5:self.stop();s.uiResult=7
        difference=self.target-s.lrAxisPos
        if self.powered and abs(difference)>1e-7:
            step=min(abs(difference),self.velocity*dt);s.lrAxisPos+=math.copysign(step,difference)
            s.lrAxisVel=math.copysign(self.velocity,difference) if step<abs(difference) else 0
        else:s.lrAxisVel=0
        if self.playing and self.points:
            index=min(int((now-self.play_start)*1000),len(self.points)-1)
            p=self.points[index];s.udiPointIndex=index;s.lrAxisPos=p.axis_pos;s.lrAxisVel=p.axis_vel;s.lrGalvoX=p.galvo_x;s.lrGalvoY=p.galvo_y
            if index==len(self.points)-1:
                self.playing=False;s.uiCoordinatorState=0;self.target=s.lrAxisPos
        hold=bool(self.request.uiFlags&1) and s.udiOwnerSession==self.request.udiSession and s.uiMode==30
        if not self.laser_prepared:self.mark_armed=False;self.burst_start=None;self.hold_prev=False
        elif not hold:self.mark_armed=True;self.hold_prev=False;self.burst_start=None
        elif not self.hold_prev:
            self.hold_prev=True
            if self.mark_armed:self.burst_start=now;self.mark_armed=False
        emitting=self.laser_prepared and self.burst_start is not None and now-self.burst_start<.1 and hold
        s.uiPulseRemainingMs=max(0,int(100-(now-self.burst_start)*1000)) if emitting else 0
        s.uiLaserState=60 if self.laser_prepared else (40 if self.laser_reset else 10)
        s.uiLaserStatus=3|(4 if self.laser_prepared else 0)|(24 if emitting else 0)
        s.uiGalvoStatus=3 if self.galvo_enabled else 1
        s.uiGalvoAck=s.uiLaserAck=(s.udiScan//100)&65535
        s.uiGalvoFrames=(s.uiGalvoFrames+int(dt*1000))&65535;s.uiLaserFrames=(s.uiLaserFrames+int(dt*1000))&65535
        s.udiFlags=4|8|16
        if self.changed and now-self.hb_at<=.5:s.udiFlags|=1
        if s.udiOwnerSession:s.udiFlags|=2
        if self.powered:s.udiFlags|=32
        if abs(s.lrAxisVel)>0:s.udiFlags|=64
        if self.galvo_enabled:s.udiFlags|=128
        if self.laser_reset and not self.laser_prepared:s.udiFlags|=256
        if self.laser_prepared:s.udiFlags|=512
        if emitting:s.udiFlags|=1024
        if self.loaded:s.udiFlags|=2048
        if self.validated:s.udiFlags|=4096
        if self.playing:s.udiFlags|=8192
        elif self.loaded and self.points and s.udiPointIndex==len(self.points)-1:s.udiFlags|=16384
        s.udiScan=(s.udiScan+max(1,int(dt*1000)))&0xffffffff

    def read_status(self):self.advance();return self.state.copy()

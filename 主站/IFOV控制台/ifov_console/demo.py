"""Presentation-only device model. It neither opens ADS nor represents hardware."""
import math
import time
from pathlib import Path
from .protocol import Request,Status,STATUS_MAGIC,VERSION,validate_request
from .workspace import Field,work_point


class DemoTransport:
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self.previous=clock();self.peer=0;self.hb=0;self.changed=False;self.seen=0;self.hb_at=0;self.owner_at=0
        self.request=Request.new();self.state=Status();self.state.udiMagic=STATUS_MAGIC;self.state.uiVersion=VERSION
        self.state.lrAxisMin=-100;self.state.lrAxisMax=200;self.state.lrAxisVmax=10
        self.state.udiCapabilities=15;self.state.uiAxisEcState=self.state.uiGalvoEcState=self.state.uiLaserEcState=8
        self.powered=False;self.target=0.;self.velocity=1.;self.galvo_enabled=False;self.galvo_target_valid=False
        self.laser_prepared=False;self.laser_reset=False;self.mark_armed=False;self.hold_prev=False;self.burst_start=None
        self.burst_duration_ms=100;self.burst_held=False
        self.loaded=False;self.validated=False;self.playing=False;self.play_start=0.;self.job=None;self.points=[]
        self.origin_valid=False;self.field=None;self.galvo_written_at=-1.
        self.directions_verified=False
        self.state.iAxisDirection=self.state.iGalvoDirectionX=self.state.iGalvoDirectionY=1
        self.state.lrGalvoMinX=self.state.lrGalvoMinY=-25
        self.state.lrGalvoMaxX=self.state.lrGalvoMaxY=25

    def connect(self):return self.read_status()
    def close(self):pass

    def stop(self):
        if self.burst_start is not None:self.state.uiPulseState=30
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
            elif r.uiMode not in (10,20,30,40,50):s.uiResult=5
            else:
                s.udiOwnerSession=r.udiSession;s.uiMode=r.uiMode;self.owner_at=now
                self.galvo_enabled=False;self.laser_prepared=False;self.galvo_target_valid=False;self.mark_armed=False;self.hold_prev=False
            return
        if s.udiOwnerSession!=r.udiSession or s.uiMode!=r.uiMode:s.uiResult=4;return
        if c==2:self.stop();return
        if s.uiMode in (10,50) and 10<=c<=15:
            if c==10:self.powered=True
            elif c==11:self.target=s.lrAxisPos;self.powered=False
            elif c==12:s.udiNcError=0
            elif c in (13,14,15):
                sign=s.iAxisDirection if r.uiCoordinateFrame else 1
                target=s.lrAxisOrigin+sign*r.lrPosition if c==13 and r.uiCoordinateFrame else r.lrPosition if c==13 else s.lrAxisPos+sign*(r.lrStep if c==14 else -r.lrStep)
                point=self.work_point(axis=target)
                if r.uiCoordinateFrame and not self.origin_valid:s.uiResult=502
                elif not self.powered:s.uiResult=101
                elif abs(self.target-s.lrAxisPos)>1e-6:s.uiResult=103
                elif s.uiMode==50 and self.galvo_target_valid and now-self.galvo_written_at<.05:s.uiResult=508
                elif self.field and not self.field.contains(*point):s.uiResult=506
                elif not s.lrAxisMin<=target<=s.lrAxisMax or not 0<r.lrVelocity<=s.lrAxisVmax or (c!=13 and r.lrStep<=0):s.uiResult=102
                else:self.target=target;self.velocity=r.lrVelocity
            else:s.uiResult=6
        elif s.uiMode in (20,50) and 20<=c<=22:
            if c==20:
                x=s.iGalvoDirectionX*r.lrGalvoX+s.lrGalvoOriginX if r.uiCoordinateFrame else r.lrGalvoX
                y=s.iGalvoDirectionY*r.lrGalvoY+s.lrGalvoOriginY if r.uiCoordinateFrame else r.lrGalvoY
                point=self.work_point(galvo_x=x,galvo_y=y)
                if r.uiCoordinateFrame and not self.origin_valid:s.uiResult=502
                elif s.uiMode==50 and abs(self.target-s.lrAxisPos)>1e-6:s.uiResult=508
                elif self.field and not self.field.contains(*point):s.uiResult=506
                elif abs(x)>25 or abs(y)>25:s.uiResult=201
                else:
                    s.lrGalvoX=x;s.lrGalvoY=y;self.galvo_target_valid=True;self.galvo_written_at=now
            elif c==21:
                if not self.galvo_target_valid:s.uiResult=202
                elif s.uiMode==50 and abs(self.target-s.lrAxisPos)>1e-6:s.uiResult=508
                else:self.galvo_enabled=True;self.galvo_written_at=now
            elif c==22:self.galvo_enabled=False
            else:s.uiResult=6
        elif s.uiMode==50 and 50<=c<=53:
            if self.playing or abs(self.target-s.lrAxisPos)>1e-6 or self.laser_prepared:s.uiResult=500
            elif c==50:
                if not self.directions_verified:s.uiResult=509
                elif not self.galvo_enabled or not self.galvo_target_valid or now-self.galvo_written_at<.05:s.uiResult=501
                else:
                    s.lrAxisOrigin=s.lrAxisPos;s.lrGalvoOriginX=s.lrGalvoX;s.lrGalvoOriginY=s.lrGalvoY
                    self.origin_valid=True;self.field=None;self.workspace_changed()
            elif c==51:
                if not self.origin_valid:s.uiResult=502
                else:
                    try:field=Field(r.lrWorkXMin,r.lrWorkYMin,r.lrWorkXMax,r.lrWorkYMax)
                    except ValueError:s.uiResult=503
                    else:
                        origin_x=s.iAxisDirection*s.lrAxisOrigin+s.iGalvoDirectionX*s.lrGalvoOriginX
                        xmin=min(s.iAxisDirection*s.lrAxisMin,s.iAxisDirection*s.lrAxisMax)-25-origin_x
                        xmax=max(s.iAxisDirection*s.lrAxisMin,s.iAxisDirection*s.lrAxisMax)+25-origin_x
                        origin_y=s.iGalvoDirectionY*s.lrGalvoOriginY
                        if not (field.xmin<=0<=field.xmax and field.ymin<=0<=field.ymax):s.uiResult=503
                        elif field.xmin<xmin or field.xmax>xmax or field.ymin< -25-origin_y or field.ymax>25-origin_y:s.uiResult=504
                        elif not field.contains(*self.work_point()):s.uiResult=505
                        else:
                            self.field=field;s.lrWorkXMin=field.xmin;s.lrWorkYMin=field.ymin;s.lrWorkXMax=field.xmax;s.lrWorkYMax=field.ymax
                            self.workspace_changed()
            elif c==52:self.origin_valid=False;self.field=None;self.workspace_changed()
            elif c==53:
                s.iAxisDirection=r.iAxisDirection;s.iGalvoDirectionX=r.iGalvoDirectionX;s.iGalvoDirectionY=r.iGalvoDirectionY
                self.directions_verified=True;self.origin_valid=False;self.field=None;self.workspace_changed()
        elif s.uiMode==30:
            if c==30:
                if self.burst_start is not None:s.uiPulseState=30
                self.laser_reset=True;self.laser_prepared=False;s.uiLaserFault=0;self.burst_start=None
            elif c==31:
                if r.uiPower==1 or r.uiPower>1000:s.uiResult=301
                elif not self.laser_reset or self.laser_prepared:s.uiResult=302
                else:self.laser_prepared=True;s.uiPower=r.uiPower;self.mark_armed=False;self.hold_prev=False
            elif c==32:
                if self.burst_start is not None:s.uiPulseState=30
                self.laser_prepared=False;self.burst_start=None
            elif c in (33,34):
                if not self.laser_prepared:s.uiResult=303
                elif r.uiPower==1 or r.uiPower>1000 or (c==33 and not r.uiPower):s.uiResult=301
                elif c==33 and self.burst_start is not None:s.uiResult=304
                elif c==33 and not 10<=r.udiLaserOnMs<=60000:s.uiResult=305
                else:
                    s.uiPower=r.uiPower
                    if c==33:
                        self.burst_start=now;self.burst_duration_ms=r.udiLaserOnMs;self.burst_held=False
                        s.uiPulseState=10;s.uiPulseDurationMs=r.udiLaserOnMs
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
                if not self.origin_valid or self.field is None:s.uiResult=507
                elif not self.loaded:s.uiResult=401
                elif any(not self.field.contains(p.axis_pos+p.galvo_x,p.galvo_y) or not s.lrAxisMin<=s.lrAxisOrigin+s.iAxisDirection*p.axis_pos<=s.lrAxisMax or abs(s.iGalvoDirectionX*p.galvo_x+s.lrGalvoOriginX)>25 or abs(s.iGalvoDirectionY*p.galvo_y+s.lrGalvoOriginY)>25 for p in self.points):
                    self.validated=False;s.uiPreflightError=4
                else:self.validated=True;s.uiPreflightError=0
            elif c==42:
                if not self.origin_valid or self.field is None:s.uiResult=507
                elif not self.loaded or not self.validated or not self.powered:s.uiResult=401
                else:self.playing=True;self.play_start=now;s.uiCoordinatorState=40
            elif c==43:s.uiCoordinatorFault=0;s.uiLaserFault=0;self.laser_reset=True
            else:s.uiResult=6

    def workspace_changed(self):
        self.state.udiWorkspaceRevision=(self.state.udiWorkspaceRevision+1)&0xffffffff or 1
        self.validated=False

    def work_point(self,axis=None,galvo_x=None,galvo_y=None):
        s=self.state
        return work_point(s.lrAxisPos if axis is None else axis,s.lrGalvoX if galvo_x is None else galvo_x,
            s.lrGalvoY if galvo_y is None else galvo_y,s.lrAxisOrigin,s.lrGalvoOriginX,s.lrGalvoOriginY,
            (s.iAxisDirection,s.iGalvoDirectionX,s.iGalvoDirectionY))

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
            p=self.points[index];s.udiPointIndex=index;s.lrAxisPos=s.lrAxisOrigin+s.iAxisDirection*p.axis_pos;s.lrAxisVel=s.iAxisDirection*p.axis_vel;s.lrGalvoX=s.lrGalvoOriginX+s.iGalvoDirectionX*p.galvo_x;s.lrGalvoY=s.lrGalvoOriginY+s.iGalvoDirectionY*p.galvo_y
            if index==len(self.points)-1:
                self.playing=False;s.uiCoordinatorState=0;self.target=s.lrAxisPos
        hold=bool(self.request.uiFlags&1) and s.udiOwnerSession==self.request.udiSession and s.uiMode==30
        if not self.laser_prepared:self.mark_armed=False;self.burst_start=None;self.hold_prev=False
        elif not hold:
            self.mark_armed=True;self.hold_prev=False
            if self.burst_held and self.burst_start is not None:self.burst_start=None;s.uiPulseState=30
        elif not self.hold_prev:
            self.hold_prev=True
            if self.mark_armed and self.burst_start is None and 10<=self.request.udiLaserOnMs<=60000:
                self.burst_start=now;self.mark_armed=False;self.burst_held=True;self.burst_duration_ms=self.request.udiLaserOnMs
                s.uiPulseState=10;s.uiPulseDurationMs=self.burst_duration_ms
        active=self.laser_prepared and self.burst_start is not None
        if active and (now-self.burst_start)*1000>=self.burst_duration_ms:
            self.burst_start=None;active=False;s.uiPulseState=20
        emitting=active and s.uiPower>=2
        s.uiPulseRemainingMs=max(0,int(self.burst_duration_ms-(now-self.burst_start)*1000)) if active else 0
        s.uiLaserState=60 if self.laser_prepared else (40 if self.laser_reset else 10)
        s.uiLaserStatus=3|(4 if self.laser_prepared else 0)|(24 if emitting else 0)
        s.uiGalvoStatus=3 if self.galvo_enabled else 1
        s.lrWorkX,s.lrWorkY=self.work_point()
        idle=not self.playing and abs(self.target-s.lrAxisPos)<1e-6 and not self.laser_prepared
        settled=self.galvo_target_valid and now-self.galvo_written_at>=.05
        s.udiWorkspaceFlags=(1 if self.origin_valid else 0)|(2 if self.field else 0)|(8 if idle else 0)|(32 if settled else 0)
        if idle and settled and self.galvo_enabled and self.directions_verified:s.udiWorkspaceFlags|=4
        if self.directions_verified:s.udiWorkspaceFlags|=64
        if self.field and self.field.contains(s.lrWorkX,s.lrWorkY):s.udiWorkspaceFlags|=16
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
        if active:s.udiFlags|=65536
        if self.loaded:s.udiFlags|=2048
        if self.validated:s.udiFlags|=4096
        if self.playing:s.udiFlags|=8192
        elif self.loaded and self.points and s.udiPointIndex==len(self.points)-1:s.udiFlags|=16384
        s.udiScan=(s.udiScan+max(1,int(dt*1000)))&0xffffffff

    def read_status(self):self.advance();return self.state.copy()

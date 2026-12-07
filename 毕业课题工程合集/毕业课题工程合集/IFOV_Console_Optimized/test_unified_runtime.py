"""Unified mode/session/epoch tests using a local fake; never opens ADS."""
import struct
import threading
import time
import unittest
from unittest.mock import patch

from ifov_console.controller import Controller
from ifov_console.demo import DemoTransport
from ifov_console.protocol import Request
from ifov_console.unified_runtime import MODE_FIELDS, PROFILE
from test_isolated_signals import FakeTransport, make_job


class FakeMutex:
    def __init__(self, *args): self.closed=False
    def close(self): self.closed=True


class UnifiedFake(FakeTransport):
    def __init__(self):
        super().__init__()
        self.profile.update(version=6)
        self.unified_profile = dict(magic=0x49464F56,version=1,
                                   signal_magic=0x49534F31,signal_version=6,cycles=6000)
        self.mode = dict(actual_mode=0,switching=0,owner=0,ack_session=0,ack_id=0,
                         error=0,epoch=0,last_ordered_id=0,guard=0,confirmed=0)
        self.demo=DemoTransport()
        self.is_local=True;self.resolved_net_id='1.2.3.4.5.6';self.server_port=851
        self.connect_count=0;self.close_count=0;self.native_writes=[];self.write_threads=set()
        self.production_requests=[];self.mode_commits=[];self.signal_commits=[]
        self.defer_mode=False;self.reject_mode=0;self.capture_delay=0
        self.hb_times=[];self.pending_mode=None;self.on_native_write=None

    def connect(self):
        self.connect_count+=1
        return self.read_status()

    def close(self):
        self.close_count+=1;super().close()

    def _sync_real(self):
        if self.mode['actual_mode'] != 1:return
        status=self.demo.read_status()
        self.values.update(duty=status.uiPower if status.has(10) else 0,
                           flags=0x301 if status.has(10) else 0x200 if status.has(9) else 0,
                           segment=1 if status.has(10) else 0,
                           axis_enabled=int(self.demo.powered),axis_powered=int(self.demo.powered))

    def _read_sum(self, fields):
        self._sync_real()
        mapping={name:self.unified_profile[key] for key,name,_ in PROFILE}
        mapping.update({name:self.mode[key] if key in self.mode else self.values[key]
                        for key,name,_ in MODE_FIELDS})
        result=[]
        for name,size in fields:
            if name in mapping:result.append(mapping[name].to_bytes(size,'little'))
            else:result.extend(super()._read_sum([(name,size)]))
        return result

    def read(self,name,size):
        mapping={name:self.unified_profile[key] for key,name,_ in PROFILE}
        if name in mapping:return mapping[name].to_bytes(size,'little')
        if self.capture_delay:time.sleep(self.capture_delay)
        return super().read(name,size)

    def read_status(self):
        return self.demo.read_status()

    def complete_mode(self):
        request=self.pending_mode
        if request is None:return
        session,ident,mode,confirmed=request
        self.pending_mode=None
        self.mode.update(actual_mode=0 if self.reject_mode else mode,switching=0,
                         owner=0 if self.reject_mode or mode==0 else session,
                         ack_session=session,ack_id=ident,error=self.reject_mode,
                         last_ordered_id=ident,epoch=self.mode['epoch']+1,
                         confirmed=int(mode==2 and confirmed and not self.reject_mode))
        self.demo.stop()
        self.values.update(duty=0,flags=0,segment=0,axis_enabled=0,axis_powered=0)

    def write_unified(self,name,data):
        self.write_threads.add(threading.get_ident())
        self.native_writes.append((name,bytes(data)))
        self.data[name]=bytes(data)
        value=int.from_bytes(data,'little') if len(data)<=4 else None
        if name=='MAIN.udiUnifiedHeartbeat':self.hb_times.append(time.monotonic())
        if name=='MAIN.udiUnifiedRequestGuard':
            self.mode['guard']=value
            if value and not value&1:
                fields=('MAIN.udiUnifiedRequestSession','MAIN.udiUnifiedRequestId',
                        'MAIN.uiUnifiedRequestedMode','MAIN.xUnifiedRequestIsolationConfirmed')
                self.pending_mode=tuple(int.from_bytes(self.data[f],'little') for f in fields)
                self.mode_commits.append(self.pending_mode)
                self.mode.update(actual_mode=0,switching=1)
                self.demo.stop();self.values.update(duty=0,flags=0,segment=0)
                if not self.defer_mode:self.complete_mode()
        elif name=='GVL_IFOV_HMI.udiRequestGuard' and value and not value&1:
            r=Request.from_buffer_copy(self.data['GVL_IFOV_HMI.stRequest'])
            epoch=int.from_bytes(self.data['MAIN.udiProductionRequestEpoch'],'little')
            session=int.from_bytes(self.data['MAIN.udiProductionRequestSession'],'little')
            ident=int.from_bytes(self.data['MAIN.udiProductionRequestId'],'little')
            if self.mode['actual_mode']!=1 or session!=self.mode['owner'] or epoch!=self.mode['epoch'] or ident!=r.udiCommandId:
                raise AssertionError('stale or unauthorized production frame')
            self.production_requests.append((r.copy(),epoch))
            self.demo.write_request(r)
        elif name.startswith('MAIN.') and name in {
                'MAIN.uiSignalCommand','MAIN.uiSignalPointCount','MAIN.uiSignalPower',
                'MAIN.aSignalGate','MAIN.aSignalSegment','MAIN.udiSignalHeartbeat',
                'MAIN.xSignalCancel','MAIN.udiSignalRequestId'}:
            if name=='MAIN.udiSignalRequestId':
                session=int.from_bytes(self.data['MAIN.udiSignalSession'],'little')
                epoch=int.from_bytes(self.data['MAIN.udiSignalEpoch'],'little')
                if self.mode['actual_mode']!=2 or session!=self.mode['owner'] or epoch!=self.mode['epoch']:
                    raise AssertionError('stale or unauthorized signal request')
                self.signal_commits.append((value,session,epoch))
            super().write_signal(name,data)
        if self.on_native_write:self.on_native_write(name,data)


class UnifiedTests(unittest.TestCase):
    def setUp(self):
        self.controllers=[]
        self.mutex_patch=patch('ifov_console.unified_runtime._TargetMutex',FakeMutex)
        self.mutex_patch.start()

    def tearDown(self):
        for c in self.controllers:
            c.disconnect()
            if c.thread:c.thread.join(4)
            self.assertFalse(c.thread and c.thread.is_alive())
        self.mutex_patch.stop()

    def wait(self,predicate,seconds=2):
        end=time.monotonic()+seconds
        while not predicate():
            if time.monotonic()>end:self.fail('mock worker wait timed out')
            time.sleep(.003)

    def connect(self,fake=None):
        fake=fake or UnifiedFake();c=Controller();self.controllers.append(c)
        with patch('ifov_console.ads.AdsTransport',return_value=fake):c.connect('ads')
        self.wait(lambda:c.connected or not c.thread.is_alive())
        self.assertTrue(c.connected,list(c.events.queue))
        return c,fake

    def switch(self,c,mode):
        c.request_runtime_mode(mode,isolation_confirmed=mode=='isolated')
        self.wait(lambda:not c.mode_switching and (c.runtime_mode==mode or not c.connected))
        self.assertTrue(c.connected,list(c.events.queue))
        self.assertEqual(c.runtime_mode,mode)

    def test_connect_is_idle_readonly_single_worker_and_no_auto_signal(self):
        c,t=self.connect()
        time.sleep(.08)
        self.assertTrue(c.unified)
        self.assertEqual(c.runtime_mode,'idle')
        self.assertEqual(t.native_writes,[])
        self.assertFalse(c.signals.connected)
        self.assertIs(c.signals.thread,c.thread)
        self.assertEqual(t.connect_count,1)

    def test_switch_ack_required_and_one_connection_survives_both_modes(self):
        c,t=self.connect();t.defer_mode=True
        c.request_runtime_mode('real')
        self.wait(lambda:t.pending_mode is not None)
        self.assertEqual(c.runtime_mode,'idle')
        self.assertTrue(c.mode_switching)
        with self.assertRaises(RuntimeError):c.submit(1,30)
        t.complete_mode();t.defer_mode=False
        self.wait(lambda:c.runtime_mode=='real' and not c.mode_switching)
        self.switch(c,'isolated')
        self.assertTrue(c.signals.connected)
        self.assertEqual(t.signal_commits,[])
        self.switch(c,'real')
        self.assertFalse(c.signals.connected)
        self.assertEqual(t.connect_count,1)
        self.assertEqual(t.close_count,0)
        self.assertEqual(t.write_threads,{c.thread.ident})

    def test_isolation_confirmation_required_before_mode_request(self):
        c,t=self.connect()
        with self.assertRaises(RuntimeError):c.request_runtime_mode('isolated')
        self.assertEqual(t.native_writes,[])

    def test_static_real_metadata_survives_signal_test_and_never_written(self):
        t=UnifiedFake()
        for k in ('permission_hardware','permission_mapping','permission_timing','permission_heartbeat','permission_commissioned'):
            t.values[k]=1
        c,t=self.connect(t);self.switch(c,'isolated')
        c.signals.start_trajectory(make_job(),power_permille=375)
        self.wait(lambda:c.signals.last_result is not None and not c.signals.busy)
        self.assertTrue(c.signals.last_result['successful'],c.signals.last_result.get('error'))
        self.assertEqual(c.signals.last_result['profile']['version'],6)
        self.assertEqual(t.signal_commits[0][1:],(c.request.udiSession,t.mode['epoch']))
        self.assertTrue(all(not name.startswith('GVL_IFOV.x') for name,_ in t.native_writes))
        self.assertEqual(t.values['permission_hardware'],1)
        self.assertEqual(t.connect_count,1)

    def test_signal_capture_maintains_shared_heartbeat(self):
        c,t=self.connect();self.switch(c,'isolated')
        t.capture_delay=.065
        c.signals.start_pulse()
        self.wait(lambda:c.signals.last_result is not None and not c.signals.busy,seconds=3)
        self.assertTrue(c.signals.last_result['successful'])
        self.assertGreater(len(t.hb_times),8)
        self.assertLess(max(b-a for a,b in zip(t.hb_times,t.hb_times[1:])),.25)
        self.assertEqual(t.write_threads,{c.thread.ident})

    def test_switch_during_signal_run_cancels_before_new_mode_commit(self):
        c,t=self.connect();self.switch(c,'isolated');t.hold=True
        c.signals.start_pulse();self.wait(lambda:bool(t.signal_commits))
        self.switch(c,'real')
        report=c.signals.last_result
        self.assertFalse(report['successful']);self.assertTrue(report['cancelled'])
        self.assertTrue(report['final_zero_output'])
        names=[n for n,_ in t.native_writes]
        cancel_indices=[i for i,(n,d) in enumerate(t.native_writes) if n=='MAIN.xSignalCancel' and d==b'\x01']
        commits=[i for i,(n,d) in enumerate(t.native_writes) if n=='MAIN.udiUnifiedRequestGuard' and not int.from_bytes(d,'little')&1]
        self.assertLess(cancel_indices[-1],commits[-1])
        self.assertEqual(len(t.signal_commits),1)

    def test_real_claim_is_stopped_and_released_before_isolated_mode(self):
        c,t=self.connect();self.switch(c,'real')
        self.wait(lambda:c.status is not None and c.status.has(0))
        c.submit(1,30);self.wait(lambda:c.status.udiOwnerSession==c.request.udiSession)
        epoch=t.mode['epoch']
        self.switch(c,'isolated')
        self.assertTrue(any(r.uiCommand==3 for r,_ in t.production_requests))
        self.assertEqual(c.status.udiOwnerSession,0)
        self.assertGreater(t.mode['epoch'],epoch)
        self.assertTrue(all(e==epoch for _,e in t.production_requests))
        self.assertEqual(t.signal_commits,[])

    def test_mode_rejection_disconnects_without_starting_test(self):
        c,t=self.connect();t.reject_mode=5
        c.request_runtime_mode('isolated',isolation_confirmed=True)
        self.wait(lambda:not c.thread.is_alive())
        self.assertFalse(c.connected)
        self.assertEqual(t.signal_commits,[])
        self.assertEqual(t.values['duty'],0)

    def test_profile_change_blocks_all_following_writes(self):
        c,t=self.connect()
        t.unified_profile['version']=99
        c.request_runtime_mode('real')
        self.wait(lambda:not c.thread.is_alive())
        self.assertEqual(t.native_writes,[])

    def test_changed_mode_epoch_blocks_production_without_reentering_real(self):
        c,t=self.connect();self.switch(c,'real')
        self.wait(lambda:bool(t.production_requests))
        t.mode.update(actual_mode=0,owner=0,epoch=t.mode['epoch']+1)
        t.demo.stop();t.values.update(duty=0,flags=0,segment=0)
        count=len(t.production_requests)
        self.wait(lambda:not c.thread.is_alive())
        self.assertEqual(len(t.production_requests),count)
        self.assertEqual([m[2] for m in t.mode_commits],[1,0])

    def test_signal_heartbeat_is_bound_before_first_test_commit(self):
        c,t=self.connect();self.switch(c,'isolated')
        self.wait(lambda:any(n=='MAIN.udiSignalHeartbeat' for n,_ in t.native_writes))
        self.assertEqual(int.from_bytes(t.data['MAIN.udiSignalSession'],'little'),c.request.udiSession)
        self.assertEqual(int.from_bytes(t.data['MAIN.udiSignalEpoch'],'little'),t.mode['epoch'])
        self.assertEqual(t.signal_commits,[])
        with self.assertRaises(RuntimeError):c.submit(1,30)
        with self.assertRaises(RuntimeError):c.begin_laser_hold(100)

    def test_remote_target_and_owned_runtime_rejected_with_zero_writes(self):
        for case in ('remote','owned'):
            with self.subTest(case=case):
                t=UnifiedFake()
                if case=='remote':t.is_local=False
                else:t.mode['owner']=123
                c=Controller();self.controllers.append(c)
                with patch('ifov_console.ads.AdsTransport',return_value=t):c.connect('ads')
                self.wait(lambda:not c.thread.is_alive())
                self.assertFalse(c.connected);self.assertEqual(t.native_writes,[])

    def test_pending_production_guard_is_not_closed_after_switch_request(self):
        c,t=self.connect();self.switch(c,'real')
        armed=[True]
        def switch_during_payload(name,data):
            if armed[0] and name=='GVL_IFOV_HMI.stRequest':
                armed[0]=False
                c.request_runtime_mode('isolated',isolation_confirmed=True)
        t.on_native_write=switch_during_payload
        self.wait(lambda:c.runtime_mode=='isolated' and not c.mode_switching)
        self.assertEqual(t.signal_commits,[])
        self.assertFalse(any(r.uiFlags&1 for r,_ in t.production_requests))

    def test_disconnect_uses_same_worker_to_confirm_idle(self):
        c,t=self.connect();self.switch(c,'isolated')
        c.disconnect();c.thread.join(3)
        self.assertFalse(c.thread.is_alive())
        self.assertEqual(t.mode['actual_mode'],0)
        self.assertEqual(t.mode['owner'],0)
        self.assertEqual(t.close_count,1)
        self.assertEqual(t.connect_count,1)

    def test_disconnect_before_mode_commit_never_enters_requested_mode(self):
        c,t=self.connect()
        once=[True]
        def disconnect_during_mode_payload(name,data):
            if once[0] and name=='MAIN.xUnifiedRequestIsolationConfirmed':
                once[0]=False;c.disconnect()
        t.on_native_write=disconnect_during_mode_payload
        c.request_runtime_mode('isolated',isolation_confirmed=True)
        self.wait(lambda:not c.thread.is_alive())
        self.assertEqual([m[2] for m in t.mode_commits],[0])
        self.assertFalse(c.signals.connected)
        self.assertFalse(any(kind=='connected' for kind,_ in c.signals.events.queue))

    def test_disconnect_while_waiting_mode_ack_supersedes_with_idle(self):
        c,t=self.connect();t.defer_mode=True
        c.request_runtime_mode('isolated',isolation_confirmed=True)
        self.wait(lambda:t.pending_mode is not None and t.pending_mode[2]==2)
        c.disconnect()
        self.wait(lambda:t.pending_mode is not None and t.pending_mode[2]==0)
        t.defer_mode=False;t.complete_mode()
        c.thread.join(3)
        self.assertFalse(c.thread.is_alive())
        self.assertFalse(c.signals.connected)
        self.assertFalse(any(kind=='connected' for kind,_ in c.signals.events.queue))
        confirmed=[data['mode'] for kind,data in c.events.queue
                   if kind=='runtime_mode' and data['confirmed']]
        self.assertNotIn('isolated',confirmed)
        self.assertEqual(t.mode['actual_mode'],0)

    def test_disconnect_after_plc_ack_before_local_mode_update_still_requests_idle(self):
        c,t=self.connect();self.switch(c,'real')
        def disconnect_after_ack(name,data):
            if (name=='MAIN.udiUnifiedRequestGuard' and not int.from_bytes(data,'little')&1
                    and t.mode['actual_mode']==2):
                self.assertEqual(c.runtime_mode,'real')
                c.disconnect()
        t.on_native_write=disconnect_after_ack
        c.request_runtime_mode('isolated',isolation_confirmed=True)
        self.wait(lambda:not c.thread.is_alive())
        self.assertEqual([m[2] for m in t.mode_commits],[1,2,0])
        self.assertEqual(t.mode['actual_mode'],0)
        self.assertEqual(t.mode['owner'],0)
        self.assertFalse(any(kind=='connected' for kind,_ in c.signals.events.queue))
        self.assertFalse(any(kind=='runtime_mode' and data['mode']=='isolated' and data['confirmed']
                             for kind,data in c.events.queue))


if __name__=='__main__':unittest.main()

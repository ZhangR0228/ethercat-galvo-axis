"""Normal HMI rechecks profile before every mailbox write, including cleanup."""
import unittest
from unittest.mock import patch

from ifov_console.ads import AdsError
from ifov_console.controller import Controller
from ifov_console.protocol import Status


class ProfileTransport:
    def __init__(self, marker=True, read_error=None):
        self.marker=marker;self.read_error=read_error;self.writes=[];self.closed=False
        self.resolved_net_id='1.2.3.4.5.6';self.is_local=True
        self.profile_reads=0;self.owns=False;self.on_status=None;self.scan=0

    def connect(self):
        return Status()

    def read(self,name,size):
        if name=='MAIN.udiUnifiedMagic':raise AdsError(1808,'no unified profile')
        self.profile_reads+=1
        assert name=='MAIN.udiIsolatedBenchMagic' and size==4
        if self.read_error:raise AdsError(self.read_error,'profile')
        return (0x49534F31 if self.marker else 0).to_bytes(size,'little')

    def write_request(self,request):
        self.writes.append(request.copy())

    def read_status(self):
        s=Status();self.scan+=1;s.udiScan=self.scan;s.udiFlags=1
        if self.owns and self.writes:
            s.udiFlags|=2;s.udiOwnerSession=self.writes[-1].udiSession;s.uiMode=30
        if self.on_status:self.on_status()
        return s

    def close(self):
        self.closed=True


class ProfileTests(unittest.TestCase):
    def test_normal_controller_rejects_any_bench_marker_without_writing(self):
        for marker in (True,False):
            with self.subTest(marker=marker):
                transport=ProfileTransport(marker)
                c=Controller()
                with patch('ifov_console.ads.AdsTransport',return_value=transport):
                    c.connect('ads');c.thread.join(2)
                self.assertFalse(c.thread.is_alive())
                self.assertFalse(c.connected)
                self.assertEqual(transport.writes,[])
                self.assertTrue(transport.closed)
                messages=list(c.events.queue)
                self.assertTrue(any(kind=='error' and '隔离测试工程' in text for kind,text in messages))

    def test_unknown_profile_read_failure_is_not_treated_as_production(self):
        transport=ProfileTransport(read_error=1861)
        c=Controller()
        with patch('ifov_console.ads.AdsTransport',return_value=transport):
            c.connect('ads');c.thread.join(2)
        self.assertEqual(transport.writes,[])
        self.assertFalse(c.connected)
        self.assertTrue(transport.closed)

    def test_running_project_switch_stops_regular_and_finally_writes(self):
        transport=ProfileTransport(read_error=1808);transport.owns=True
        def change_profile():
            transport.read_error=None
        transport.on_status=change_profile
        c=Controller()
        with patch('ifov_console.ads.AdsTransport',return_value=transport):
            c.connect('ads');c.thread.join(2)
        self.assertFalse(c.thread.is_alive())
        self.assertEqual(len(transport.writes),1)
        self.assertEqual(transport.writes[0].uiCommand,0)
        # Connect, first write, next write and finally all check identity.
        self.assertGreaterEqual(transport.profile_reads,4)
        self.assertTrue(transport.closed)

    def test_finally_checks_profile_even_without_another_loop_iteration(self):
        transport=ProfileTransport(read_error=1808);transport.owns=True
        c=Controller()
        def change_and_disconnect():
            transport.read_error=None
            c.disconnect()
        transport.on_status=change_and_disconnect
        with patch('ifov_console.ads.AdsTransport',return_value=transport):
            c.connect('ads');c.thread.join(2)
        self.assertFalse(c.thread.is_alive())
        self.assertEqual(len(transport.writes),1)
        self.assertEqual(transport.profile_reads,3)
        self.assertTrue(any(kind=='error' and '退出时未写入停止邮箱' in text
                            for kind,text in list(c.events.queue)))

    def test_communication_failure_after_connect_does_not_allow_cleanup_write(self):
        transport=ProfileTransport(read_error=1808);transport.owns=True
        transport.on_status=lambda:setattr(transport,'read_error',1861)
        c=Controller()
        with patch('ifov_console.ads.AdsTransport',return_value=transport):
            c.connect('ads');c.thread.join(2)
        self.assertFalse(c.thread.is_alive())
        self.assertEqual(len(transport.writes),1)
        self.assertGreaterEqual(transport.profile_reads,4)

    def test_absent_marker_allows_regular_and_final_stop_on_same_profile(self):
        transport=ProfileTransport(read_error=1808);transport.owns=True
        c=Controller();transport.on_status=c.disconnect
        with patch('ifov_console.ads.AdsTransport',return_value=transport):
            c.connect('ads');c.thread.join(2)
        self.assertFalse(c.thread.is_alive())
        self.assertEqual([r.uiCommand for r in transport.writes],[0,3])
        self.assertEqual(transport.profile_reads,3)
        self.assertEqual(transport.writes[-1].uiFlags,0)

    def test_demo_never_reads_ads_profile(self):
        transport=ProfileTransport();transport.owns=True
        c=Controller();transport.on_status=c.disconnect
        with patch('ifov_console.demo.DemoTransport',return_value=transport), \
             patch('ifov_console.controller.verify_production_profile',side_effect=AssertionError('ADS check in demo')) as verify:
            c.connect('demo');c.thread.join(2)
        self.assertFalse(c.thread.is_alive())
        verify.assert_not_called()
        self.assertEqual(transport.profile_reads,0)
        self.assertEqual([r.uiCommand for r in transport.writes],[0,3])


if __name__=='__main__':unittest.main()

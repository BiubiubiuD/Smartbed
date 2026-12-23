import asyncio
from datetime import datetime
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from custom_components.smartbed.commands import (
    MOTION, MASSAGE_KEYS, STOP, alarm_frame, encode_command, sync_clock, ALARM_OFF,
)
from custom_components.smartbed.control import ControlSession, ControlError
from test_smartbed_ha import FakeClient, report
from custom_components.smartbed.protocol import REPORT_ALARM

USER = SimpleNamespace(user_id="synthetic-user", parent_id=None)
AUTO = SimpleNamespace(user_id="synthetic-user", parent_id="automation")


class CommandsTest(unittest.TestCase):
    def test_known_frames_and_no_raw(self):
        self.assertEqual(encode_command("foot_up"), b"\x05\x02\0\0\0\x04\0")
        self.assertEqual(encode_command("stop"), STOP)
        self.assertEqual(len(MOTION), 11)
        self.assertEqual(len(MASSAGE_KEYS), 17)
        self.assertEqual(len(set(encode_command(k) for k in MOTION)), 11)
        self.assertEqual(encode_command("massage_timer_30"), b"\x03\x03\x01\x03\0")
        self.assertEqual(alarm_frame(7, 30, 127, "flat"), bytes((7,5,255,9,7,30,0,1,0)))
        self.assertEqual(sync_clock(datetime(2026,1,1,7,8,9)), bytes((7,4,26,1,1,4,7,8,9)))
        for bad in ("raw", "unknown", "\x05"):
            with self.assertRaises(ValueError):
                encode_command(bad)
        with self.assertRaises(ValueError):
            alarm_frame(24,0,0,"massage")


class ControlTest(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_and_automation_no_connect(self):
        async def connect():
            raise AssertionError("Must not connect")
        guard = ControlSession(connect,{})
        with self.assertRaises(ControlError):
            await guard.execute("foot_up",USER)
        with self.assertRaises(ControlError):
            guard.arm(USER)
        guard.set_options({"motion":True})
        with self.assertRaises(ControlError):
            guard.arm(AUTO)
        with self.assertRaises(ControlError):
            await guard.stop(AUTO)
        guard.arm(USER)
        with self.assertRaises(ControlError):
            await guard.execute("flat",USER)

    async def test_pulse_single_shot_and_cleanup(self):
        client = FakeClient({})
        async def connect():
            return client
        guard=ControlSession(connect,{"motion":True})
        guard.arm(USER)
        with patch("custom_components.smartbed.control.PULSE_SECONDS",0.01):
            await guard.execute("foot_up",USER)
        self.assertEqual([x[0] for x in client.writes], [encode_command("foot_up"),STOP])
        self.assertTrue(client.disconnected)
        with self.assertRaises(ControlError):
            await guard.execute("foot_up",USER)

    async def test_stop_priority_and_discard_second_motion(self):
        client = FakeClient({})
        async def connect():
            return client
        guard=ControlSession(connect,{"motion":True})
        guard.arm(USER)
        task=asyncio.create_task(guard.execute("foot_up",USER))
        while not client.writes:
            await asyncio.sleep(0)
        with self.assertRaises(ControlError):
            await guard.execute("head_up",USER)
        await guard.stop(USER)
        await task
        self.assertEqual([x[0] for x in client.writes],[encode_command("foot_up"),STOP])

    async def test_timeout_stop_attempt_not_replay(self):
        client=FakeClient({})
        original=client.write_gatt_char
        async def write(c,d,*,response):
            await original(c,d,response=response)
            if bytes(d)!=STOP:
                await asyncio.sleep(1)
        client.write_gatt_char=write
        async def connect(): return client
        guard=ControlSession(connect,{"motion":True})
        guard.arm(USER)
        with patch("custom_components.smartbed.control.WRITE_TIMEOUT",0.02):
            with self.assertRaisesRegex(ControlError,"timeout"):
                await guard.execute("foot_up",USER)
        self.assertEqual([x[0] for x in client.writes],[encode_command("foot_up"),STOP])
        self.assertTrue(client.disconnected)

    async def test_disconnect_reports_stop_unconfirmed(self):
        client=FakeClient({})
        original=client.write_gatt_char
        async def write(c,d,*,response):
            await original(c,d,response=response)
            client.is_connected=False
        client.write_gatt_char=write
        async def connect(): return client
        guard=ControlSession(connect,{"motion":True})
        guard.arm(USER)
        with patch("custom_components.smartbed.control.PULSE_SECONDS",0.01):
            with self.assertRaisesRegex(ControlError,"STOP delivery"):
                await guard.execute("foot_up",USER)
        self.assertTrue(client.disconnected)
        self.assertEqual(len(client.writes),1)

    async def test_alarm_only_massage_and_clock_check(self):
        client=FakeClient({b"\x00\xc0":[report(REPORT_ALARM,i9=0)]})
        async def connect():return client
        guard=ControlSession(connect,{"alarm":True,"massage":True,"alarm_massage":True,
                                      "alarm_hour":8,"alarm_minute":5,"alarm_days":0})
        guard.arm(USER)
        await guard.execute("set_alarm", USER, datetime(2026,1,1,7,8,9))
        self.assertEqual([x[0] for x in client.writes],
                         [b"\x00\xc0",sync_clock(datetime(2026,1,1,7,8,9)),alarm_frame(8,5,0,"massage")])

    async def test_expired_after_connect_does_not_send(self):
        clock = [0.0]
        client = FakeClient({})
        async def connect():
            clock[0] = 31.0
            return client
        guard = ControlSession(connect, {"motion":True}, clock=lambda: clock[0])
        guard.arm(USER)
        with self.assertRaisesRegex(ControlError, "expired"):
            await guard.execute("foot_up", USER)
        self.assertEqual(client.writes, [])
        self.assertTrue(client.disconnected)

    async def test_existing_active_alarm_refuses_clock_and_alarm(self):
        client = FakeClient({b"\x00\xc0":[report(REPORT_ALARM,i9=1,i6=7,i7=10)]})
        async def connect(): return client
        guard=ControlSession(connect, {"alarm":True,"massage":True,"alarm_massage":True})
        guard.arm(USER)
        with self.assertRaisesRegex(ControlError, "Existing alarm"):
            await guard.execute("set_alarm",USER)
        self.assertEqual([x[0] for x in client.writes],[b"\x00\xc0"])
        self.assertTrue(client.disconnected)

    async def test_cancel_motion_attempts_stop_and_disconnect(self):
        client=FakeClient({})
        async def connect():return client
        guard=ControlSession(connect,{"motion":True})
        guard.arm(USER)
        task=asyncio.create_task(guard.execute("foot_up",USER))
        while not client.writes:
            await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError): await task
        self.assertEqual([x[0] for x in client.writes],[encode_command("foot_up"),STOP])
        self.assertTrue(client.disconnected)


if __name__ == "__main__": unittest.main()

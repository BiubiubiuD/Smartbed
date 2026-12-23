"""Serialized, guarded commands; no queues, repeats, or remote raw writes."""
import asyncio
import time
from datetime import datetime
from .commands import (
    ALARM_OFF, MASSAGE_KEYS, MOTION, PRESETS, STOP, alarm_frame, encode_command, sync_clock,
)
from .const import NOTIFY_UUID, SERVICE_UUID, WRITE_UUID
from .protocol import REPORT_ALARM, parse_report

ARM_SECONDS = 30
PULSE_SECONDS = 0.3
WRITE_TIMEOUT = 1.0


class ControlError(Exception):
    """Command refused or outcome unconfirmed."""


def direct_context(context):
    # Defense-in-depth, not physical presence verification; HA users must not
    # automate motion or massage. A remote API token can still have a user id.
    return bool(context and context.user_id and not context.parent_id)


class ControlSession:
    def __init__(self, connect, options, clock=time.monotonic):
        self.connect = connect
        self.options = options
        self.clock = clock
        self.lock = asyncio.Lock()
        self.arm_until = 0.0
        self.arm_user = None
        self.stop_requested = asyncio.Event()
        self.running = None
        self.motion_done = asyncio.Event()
        self.motion_error = False
        self.closing = False

    def set_options(self, options):
        self.options = options
        self.disarm()

    def arm(self, context):
        if (
            self.closing or self.lock.locked() or not direct_context(context)
            or not (self.options.get("motion") or self.options.get("massage") or self.options.get("alarm"))
        ):
            raise ControlError("Arm refused: direct manual use with confirmed capabilities only")
        self.arm_until = self.clock() + ARM_SECONDS
        self.arm_user = context.user_id

    def disarm(self):
        self.arm_until, self.arm_user = 0.0, None

    def _authorize(self, context, name):
        if not direct_context(context):
            raise ControlError("Direct authenticated user operation required")
        if name in MOTION:
            enabled = self.options.get("motion") and (name not in PRESETS or self.options.get("presets"))
        elif name in MASSAGE_KEYS:
            enabled = self.options.get("massage")
        elif name in ("alarm_off", "sync_clock", "set_alarm"):
            enabled = self.options.get("alarm")
        else:
            raise ControlError("Unknown command")
        if not enabled:
            raise ControlError("Capability is disabled until manually confirmed")
        if name != "alarm_off":
            if self.clock() >= self.arm_until or self.arm_user != context.user_id:
                raise ControlError("Press arm in person first; permission is one-shot and expires in 30s")
            self.disarm()

    async def execute(self, name, context, now=None):
        if name == "stop":
            return await self.stop(context)
        if self.closing or self.lock.locked():
            self.disarm()
            raise ControlError("Busy; command discarded, never queued")
        request_until = self.arm_until
        self._authorize(context, name)
        async with self.lock:
            self.stop_requested.clear()
            self.running = name
            if name in MOTION:
                self.motion_done.clear()
                self.motion_error = False
            client = None
            try:
                client = await self.connect()
                write, response = _find_write(client)
                if self.stop_requested.is_set():
                    raise ControlError("Command cancelled by STOP")
                if name != "alarm_off" and self.clock() >= request_until:
                    raise ControlError("Authorization expired before sending; no action sent")
                if name in MOTION:
                    await _pulse(client, write, response, encode_command(name), self.stop_requested)
                    if self.stop_requested.is_set():
                        # A user STOP interrupted the pulse; STOP already attempted.
                        return
                elif name == "alarm_off":
                    await _write(client, write, response, ALARM_OFF)
                elif name in ("sync_clock", "set_alarm"):
                    # Never change the clock of an existing armed alarm; doing
                    # so could cause an unexpected immediate wake-up/motion.
                    await _require_alarm_off(client, write, response)
                    if name == "set_alarm":
                        if not self.options.get("massage") or not self.options.get("alarm_massage"):
                            raise ControlError("Alarm scheduling requires confirmed massage hardware and separate opt-in")
                        frame = alarm_frame(
                            self.options.get("alarm_hour", 7),
                            self.options.get("alarm_minute", 0),
                            self.options.get("alarm_days", 0),
                            "massage",  # posture alarm is intentionally not dispatched
                        )
                    if self.stop_requested.is_set():
                        raise ControlError("Command cancelled by STOP")
                    await _write(client, write, response, sync_clock(now or datetime.now()))
                    if name == "set_alarm" and not self.stop_requested.is_set():
                        await _write(client, write, response, frame)
                else:
                    await _write(client, write, response, encode_command(name))
            except asyncio.CancelledError:
                raise
            except ControlError:
                if name in MOTION:
                    self.motion_error = True
                raise
            except Exception as exc:
                if name in MOTION:
                    self.motion_error = True
                raise ControlError("BLE result not confirmed; check device manually") from exc
            finally:
                if client is not None:
                    await _disconnect(client)
                self.running = None
                if name in MOTION:
                    self.motion_done.set()

    async def stop(self, context=None):
        """Prioritize STOP on an active pulse; no concurrent GATT write."""
        if not direct_context(context):
            raise ControlError("Direct authenticated user operation required")
        self.disarm()
        self.stop_requested.set()
        if self.lock.locked():
            if self.running in MOTION:
                # Wait briefly for its priority STOP path, never send a second
                # overlapping GATT operation or reissue motion.
                try:
                    await asyncio.wait_for(self.motion_done.wait(), 3.0)
                except asyncio.TimeoutError as exc:
                    raise ControlError("STOP pending; use physical remote immediately") from exc
                if self.motion_error:
                    raise ControlError("STOP not confirmed; use physical remote immediately")
                return
            raise ControlError("Other operation busy; use physical STOP immediately")
        if self.closing:
            raise ControlError("Integration unloading; use physical remote")
        if not direct_context(context):
            raise ControlError("Direct authenticated user operation required")
        async with self.lock:
            client = None
            self.running = "stop"
            try:
                client = await self.connect()
                write, response = _find_write(client)
                await _write(client, write, response, STOP)
            except Exception as exc:
                raise ControlError("STOP delivery not confirmed; use physical remote immediately") from exc
            finally:
                if client is not None:
                    await _disconnect(client)
                self.running = None


def _find_write(client):
    service = client.services.get_service(SERVICE_UUID)
    if not service:
        raise ControlError("Unexpected Bluetooth service")
    char = service.get_characteristic(WRITE_UUID)
    if not char:
        raise ControlError("Missing write characteristic")
    response = "write" in char.properties
    if not response and "write-without-response" not in char.properties:
        raise ControlError("Characteristic not writable")
    return char, response


async def _write(client, char, response, data):
    if not client.is_connected:
        raise ControlError("Bluetooth disconnected; physical result not verified")
    operation = asyncio.create_task(client.write_gatt_char(char, data, response=response))
    try:
        done, _ = await asyncio.wait((operation,), timeout=WRITE_TIMEOUT)
        if not done:
            raise asyncio.TimeoutError
        operation.result()
    finally:
        if not operation.done():
            operation.cancel()
            try:
                await operation
            except (asyncio.CancelledError, Exception):
                pass


async def _pulse(client, char, response, frame, event):
    # Even a timed-out start may have reached hardware. Never retry it. Always
    # attempt STOP, including after cancellation, before dropping the client.
    try:
        try:
            await _write(client, char, response, frame)
        except asyncio.TimeoutError as exc:
            raise ControlError("Motion write timeout; outcome unknown") from exc
        try:
            await asyncio.wait_for(event.wait(), PULSE_SECONDS)
        except asyncio.TimeoutError:
            pass
    finally:
        try:
            await _write(client, char, response, STOP)
        except Exception as exc:
            raise ControlError("STOP delivery not confirmed; use physical remote immediately") from exc


async def _require_alarm_off(client, char, response):
    service = client.services.get_service(SERVICE_UUID)
    notify = service.get_characteristic(NOTIFY_UUID)
    if not notify:
        raise ControlError("Missing status characteristic")
    future = asyncio.get_running_loop().create_future()
    def receive(_sender, data):
        result = parse_report(data)
        if result and result[0] == REPORT_ALARM and not future.done():
            future.set_result(result[1]["alarm_enabled"])
    try:
        await asyncio.wait_for(client.start_notify(notify, receive), 5)
        await _write(client, char, response, bytes((0, 0xC0)))
        if await asyncio.wait_for(future, 4) is not False:
            raise ControlError("Existing alarm is enabled; disable and verify before changing clock")
    finally:
        try:
            await asyncio.wait_for(client.stop_notify(notify), 5)
        except Exception:
            pass


async def _disconnect(client):
    try:
        await asyncio.wait_for(client.disconnect(), 5)
    except Exception:
        pass

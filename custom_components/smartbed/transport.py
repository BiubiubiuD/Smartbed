"""A bounded status poll over a client supplied by HA's Bluetooth integration."""
import asyncio
from .const import NOTIFY_UUID, SERVICE_UUID, WRITE_UUID
from .protocol import STATUS_QUERIES, Status, parse_report

class PollError(Exception):
    """A protocol mismatch or missing fresh report."""


async def read_status(client, query_timeout=4.0):
    """Read known status queries only; always release client and notification.

    The caller passes a newly connected client. A result never carries fields
    from an earlier poll. If one query times out, the other can still succeed.
    """
    queue = asyncio.Queue(maxsize=16)
    subscribed = False

    def receive(_sender, data):
        report = parse_report(data)
        if report is not None and not queue.full():
            queue.put_nowait(report)

    async def wait_for_kind(kind):
        while True:
            report = await queue.get()
            if report[0] == kind:
                return report[1]

    try:
        service = client.services.get_service(SERVICE_UUID)
        if service is None:
            raise PollError("NUS service not present")
        write = service.get_characteristic(WRITE_UUID)
        notify = service.get_characteristic(NOTIFY_UUID)
        if write is None or notify is None or not (
            "notify" in notify.properties or "indicate" in notify.properties
        ):
            raise PollError("Required status characteristics not present")
        response = "write" in write.properties
        if not response and "write-without-response" not in write.properties:
            raise PollError("Status query characteristic cannot be written")
        await asyncio.wait_for(client.start_notify(notify, receive), 10)
        subscribed = True
        values = {}
        received = False
        for kind, frame in STATUS_QUERIES:
            # Discard unsolicited/stale frames before each new query.
            while not queue.empty():
                queue.get_nowait()
            await asyncio.wait_for(client.write_gatt_char(write, frame, response=response), 10)
            try:
                values.update(await asyncio.wait_for(wait_for_kind(kind), query_timeout))
                received = True
            except asyncio.TimeoutError:
                continue
        if not received:
            raise PollError("No fresh status replies")
        return Status(**values)
    finally:
        # Deliberately do not issue motor, stop, alarm or massage control commands.
        if subscribed and client.is_connected:
            try:
                await asyncio.wait_for(client.stop_notify(NOTIFY_UUID), 5)
            except Exception:
                pass
        try:
            await asyncio.wait_for(client.disconnect(), 5)
        except Exception:
            pass

"""Poll only the user-selected connectable BLE device through HA."""
import asyncio
import logging
from datetime import timedelta
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from .const import DOMAIN, POLL_SECONDS
from .transport import read_status
from .control import ControlSession, ControlError
from .commands import MOTION

_LOGGER = logging.getLogger(__name__)


class SmartbedCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN,
            update_interval=timedelta(seconds=POLL_SECONDS),
        )
        self._address = entry.data[CONF_ADDRESS]
        self._closing = False
        self._operation = None
        self._control_operation = None
        self.control = ControlSession(self._connect, entry.options)
        self.entry = entry

    async def _async_update_data(self):
        if self._closing:
            raise UpdateFailed("Integration unloading")
        operation = asyncio.create_task(self._async_poll())
        self._operation = operation
        try:
            return await operation
        except asyncio.CancelledError:
            raise
        except Exception as error:
            raise UpdateFailed("Smartbed fresh status unavailable") from error
        finally:
            if self._operation is operation:
                self._operation = None

    async def _async_poll(self):
        if self.control.lock.locked():
            raise UpdateFailed("Control operation busy")
        async with self.control.lock:
            self.control.running = "poll"
            try:
                return await read_status(await self._connect())
            finally:
                self.control.running = None

    async def _connect(self):
        device = bluetooth.async_ble_device_from_address(
            self.hass, self._address, connectable=True
        )
        if device is None:
            raise ControlError("No connectable adapter can reach selected device")
        return await establish_connection(
            BleakClientWithServiceCache, device, "Smartbed", max_attempts=2,
        )

    async def async_action(self, action, context, now=None):
        if self._closing:
            raise ControlError("Integration unloading")
        if self.control.options != self.entry.options:
            self.control.set_options(self.entry.options)
        if action == "arm":
            self.control.arm(context)
            return
        if action == "stop" and self.control.running in MOTION:
            await self.control.stop(context)
            return
        if self._control_operation is not None:
            self.control.disarm()
            raise ControlError("Busy; command discarded")
        operation = asyncio.create_task(self.control.execute(action, context, now))
        self._control_operation = operation
        try:
            await operation
        finally:
            if self._control_operation is operation:
                self._control_operation = None

    async def async_close(self):
        self._closing = True
        self.control.closing = True
        self.control.disarm()
        self.control.stop_requested.set()
        if self._control_operation is not None:
            operation = self._control_operation
            operation.cancel()
            try:
                await operation
            except asyncio.CancelledError:
                pass
            except Exception:
                _LOGGER.warning("Control cleanup outcome uncertain; check physical bed")
        if self._operation is not None:
            self._operation.cancel()
            try:
                await self._operation
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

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
        device = bluetooth.async_ble_device_from_address(
            self.hass, self._address, connectable=True
        )
        if device is None:
            raise UpdateFailed("No connectable adapter can reach selected device")
        # Home Assistant picks the appropriate local adapter or active proxy.
        # Use a fresh client every poll. Query transport always disconnects it.
        client = await establish_connection(
            BleakClientWithServiceCache, device, "Smartbed", max_attempts=2,
        )
        return await read_status(client)

    async def async_close(self):
        self._closing = True
        if self._operation is not None:
            self._operation.cancel()
            try:
                await self._operation
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

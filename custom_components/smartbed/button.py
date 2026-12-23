"""Manual action buttons. No raw command service or unattended motor API."""
from homeassistant.components.button import ButtonEntity
from homeassistant.const import CONF_ADDRESS
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util
from .commands import MASSAGE_KEYS, MOTION
from .const import DOMAIN
from .control import ControlError

_LABELS = {
    "arm": "Arm one supervised action (30 s)",
    "stop": "STOP (check bed physically)",
    "sync_clock": "Sync clock only if existing alarm off",
    "set_alarm": "Set configured massage-only alarm",
    "alarm_off": "Disable alarm",
}


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    keys = ["arm", "stop", *MOTION, *sorted(MASSAGE_KEYS), "sync_clock", "set_alarm", "alarm_off"]
    async_add_entities(SmartbedAction(coordinator, entry, key) for key in keys)


class SmartbedAction(CoordinatorEntity, ButtonEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key):
        super().__init__(coordinator)
        address = entry.data[CONF_ADDRESS]
        self._entry = entry
        self._key = key
        self._attr_unique_id = f"{address}_action_{key}"
        self._attr_name = _LABELS.get(key, f"Manual {key.replace('_', ' ')}")
        self._attr_entity_registry_enabled_default = key in ("stop", "arm")
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, address)}, name="Smartbed")

    @property
    def available(self):
        options = self._entry.options
        if self._key == "stop":
            # Always permit user to request STOP; not proof of connectivity.
            return True
        if self._key == "arm":
            return any(options.get(key) for key in ("motion", "massage", "alarm"))
        if self._key in MOTION:
            from .commands import PRESETS
            return bool(options.get("motion") and (self._key not in PRESETS or options.get("presets")))
        if self._key in MASSAGE_KEYS:
            return bool(options.get("massage"))
        if self._key == "set_alarm":
            return bool(options.get("alarm") and options.get("alarm_massage") and options.get("massage"))
        return bool(options.get("alarm"))

    async def async_press(self):
        if not self.available:
            raise HomeAssistantError("Smartbed capability disabled")
        try:
            await self.coordinator.async_action(self._key, self._context, dt_util.now())
        except ControlError as exc:
            raise HomeAssistantError(str(exc)) from exc

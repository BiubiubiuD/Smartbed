"""Diagnostic controller fields only, never physical control entities."""
from homeassistant.const import CONF_ADDRESS, EntityCategory
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN

_FIELDS = {
    "massage_head_code": "Reported head massage code (unverified capability)",
    "massage_foot_code": "Reported foot massage code (unverified capability)",
    "alarm_enabled": "Reported alarm enabled",
    "alarm_time": "Reported alarm time",
}


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SmartbedStatusSensor(coordinator, entry, key, name)
        for key, name in _FIELDS.items()
    )


class SmartbedStatusSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry, key, name):
        super().__init__(coordinator)
        self._key = key
        address = entry.data[CONF_ADDRESS]
        self._attr_unique_id = f"{address}_{key}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, address)}, name="Smartbed"
        )

    @property
    def available(self):
        return (
            super().available and self.coordinator.data is not None
            and getattr(self.coordinator.data, self._key) is not None
        )

    @property
    def native_value(self):
        if not self.available:
            return None
        value = getattr(self.coordinator.data, self._key)
        if self._key == "alarm_enabled":
            return "on" if value else "off"
        return value

"""Smartbed Home Assistant integration."""
from .const import DOMAIN


async def async_setup_entry(hass, entry):
    """Set up only an explicitly accepted device config entry."""
    from homeassistant.const import Platform
    from .coordinator import SmartbedCoordinator

    coordinator = SmartbedCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    try:
        await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR, Platform.BUTTON])
    except Exception:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        await coordinator.async_close()
        raise
    return True


async def async_unload_entry(hass, entry):
    """Stop polling and release any in-progress connection."""
    from homeassistant.const import Platform

    if not await hass.config_entries.async_unload_platforms(entry, [Platform.SENSOR, Platform.BUTTON]):
        return False
    coordinator = hass.data[DOMAIN].pop(entry.entry_id, None)
    if coordinator is not None:
        await coordinator.async_close()
    return True

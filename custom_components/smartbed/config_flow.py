"""Discovery is passive; confirmation does not connect or send commands."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS
from .const import DOMAIN
from .protocol import matches_name


class SmartbedConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    def async_get_options_flow(config_entry):
        return SmartbedOptionsFlow()

    async def async_step_bluetooth(self, discovery_info):
        if not discovery_info.connectable or not matches_name(discovery_info.name):
            return self.async_abort(reason="not_supported")
        self._address = discovery_info.address.upper()
        await self.async_set_unique_id(self._address)
        self._abort_if_unique_id_configured()
        self.context["title_placeholders"] = {"address": self._address}
        return await self.async_step_confirm()

    async def async_step_user(self, user_input=None):
        if not bluetooth.async_scanner_count(self.hass, connectable=True):
            return self.async_abort(reason="no_connectable_adapter")
        options = {
            info.address.upper(): f"{info.name} ({info.address})"
            for info in bluetooth.async_discovered_service_info(self.hass, connectable=True)
            if matches_name(info.name) and info.connectable
        }
        for configured in self._async_current_entries():
            options.pop(configured.unique_id, None)
        if not options:
            return self.async_abort(reason="no_devices_found")
        errors = {}
        if user_input is not None:
            selected = user_input.get(CONF_ADDRESS)
            if selected in options:
                self._address = selected
                await self.async_set_unique_id(self._address)
                self._abort_if_unique_id_configured()
                self.context["title_placeholders"] = {"address": self._address}
                return await self.async_step_confirm()
            errors["base"] = "device_gone"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(options)}),
            errors=errors,
        )

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(
                title="Smartbed",
                data={CONF_ADDRESS: self._address},
            )
        return self.async_show_form(
            step_id="confirm",
            description_placeholders={"address": self._address},
        )

class SmartbedOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        options = self.config_entry.options
        defaults = {
            "motion": False, "presets": False, "massage": False, "alarm": False,
            "alarm_massage": False, "alarm_hour": 7, "alarm_minute": 0, "alarm_days": 0,
        }
        schema = {
            vol.Required(key, default=options.get(key, value)): bool
            for key, value in defaults.items() if type(value) is bool
        }
        for key, low, high in (("alarm_hour", 0, 23), ("alarm_minute", 0, 59), ("alarm_days", 0, 127)):
            schema[vol.Required(key, default=options.get(key, defaults[key]))] = vol.All(int, vol.Range(min=low, max=high))
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema))

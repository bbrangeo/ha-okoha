"""Config and options flows for OkoVision."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .const import (
    CONF_BOILER_STATE,
    CONF_BURNER_HOURS,
    CONF_BURNER_STARTS,
    CONF_MODULATION,
    CONF_OUTDOOR_TEMP,
    CONF_SCAN_INTERVAL,
    DEFAULT_EFFICIENCY,
    DEFAULT_KG_PER_HOUR,
    DEFAULT_NAME,
    DEFAULT_NOMINAL_KW,
    DEFAULT_PCI,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SOURCE_ENTITIES,
    DEFAULT_SURFACE_M2,
    DEFAULT_TREF,
    DOMAIN,
    OPT_EFFICIENCY,
    OPT_KG_PER_HOUR,
    OPT_NOMINAL_KW,
    OPT_PCI,
    OPT_SURFACE,
    OPT_TREF,
)


def _entity_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, DEFAULT_NAME)): str,
            vol.Required(
                CONF_BURNER_HOURS,
                default=defaults.get(CONF_BURNER_HOURS, DEFAULT_SOURCE_ENTITIES[CONF_BURNER_HOURS]),
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            vol.Required(
                CONF_BURNER_STARTS,
                default=defaults.get(
                    CONF_BURNER_STARTS, DEFAULT_SOURCE_ENTITIES[CONF_BURNER_STARTS]
                ),
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            vol.Required(
                CONF_OUTDOOR_TEMP,
                default=defaults.get(
                    CONF_OUTDOOR_TEMP, DEFAULT_SOURCE_ENTITIES[CONF_OUTDOOR_TEMP]
                ),
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            vol.Required(
                CONF_MODULATION,
                default=defaults.get(CONF_MODULATION, DEFAULT_SOURCE_ENTITIES[CONF_MODULATION]),
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            vol.Required(
                CONF_BOILER_STATE,
                default=defaults.get(
                    CONF_BOILER_STATE, DEFAULT_SOURCE_ENTITIES[CONF_BOILER_STATE]
                ),
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): vol.All(vol.Coerce(int), vol.Range(min=15, max=3600)),
        }
    )


def _options_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(OPT_PCI, default=defaults.get(OPT_PCI, DEFAULT_PCI)): vol.All(
                vol.Coerce(float), vol.Range(min=3.5, max=6.0)
            ),
            vol.Required(
                OPT_EFFICIENCY, default=defaults.get(OPT_EFFICIENCY, DEFAULT_EFFICIENCY)
            ): vol.All(vol.Coerce(float), vol.Range(min=70.0, max=100.0)),
            vol.Required(OPT_TREF, default=defaults.get(OPT_TREF, DEFAULT_TREF)): vol.All(
                vol.Coerce(float), vol.Range(min=15.0, max=22.0)
            ),
            vol.Required(
                OPT_SURFACE, default=defaults.get(OPT_SURFACE, DEFAULT_SURFACE_M2)
            ): vol.All(vol.Coerce(float), vol.Range(min=40.0, max=400.0)),
            vol.Required(
                OPT_KG_PER_HOUR, default=defaults.get(OPT_KG_PER_HOUR, DEFAULT_KG_PER_HOUR)
            ): vol.All(vol.Coerce(float), vol.Range(min=0.3, max=5.0)),
            vol.Required(
                OPT_NOMINAL_KW, default=defaults.get(OPT_NOMINAL_KW, DEFAULT_NOMINAL_KW)
            ): vol.All(vol.Coerce(float), vol.Range(min=5.0, max=32.0)),
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): vol.All(vol.Coerce(int), vol.Range(min=15, max=3600)),
        }
    )


class OkovisionConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for OkoVision."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if user_input is None:
            return self.async_show_form(step_id="user", data_schema=_entity_schema({}))

        await self.async_set_unique_id(f"{DOMAIN}_{user_input[CONF_NAME].lower()}")
        self._abort_if_unique_id_configured()

        data = {k: user_input[k] for k in user_input if k != CONF_NAME}
        data[CONF_NAME] = user_input[CONF_NAME]
        return self.async_create_entry(
            title=user_input[CONF_NAME],
            data=data,
            options={
                OPT_PCI: DEFAULT_PCI,
                OPT_EFFICIENCY: DEFAULT_EFFICIENCY,
                OPT_TREF: DEFAULT_TREF,
                OPT_SURFACE: DEFAULT_SURFACE_M2,
                OPT_KG_PER_HOUR: DEFAULT_KG_PER_HOUR,
                OPT_NOMINAL_KW: DEFAULT_NOMINAL_KW,
                CONF_SCAN_INTERVAL: user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        return OkovisionOptionsFlow(config_entry)


class OkovisionOptionsFlow(config_entries.OptionsFlow):
    """Calibration and scan options."""

    def __init__(self, entry: config_entries.ConfigEntry) -> None:
        self._entry = entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        defaults = {**self._entry.options}
        defaults.setdefault(
            CONF_SCAN_INTERVAL,
            self._entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
        return self.async_show_form(step_id="init", data_schema=_options_schema(defaults))

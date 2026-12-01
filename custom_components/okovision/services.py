"""OkoVision services."""

from __future__ import annotations

import logging
import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import DATA_COORDINATOR, DOMAIN

_LOGGER = logging.getLogger(__name__)

SERVICE_RECALCULATE_TODAY = "recalculate_today"

SERVICE_SCHEMA = vol.Schema(
    {
        vol.Optional("entry_id"): cv.string,
    }
)


async def async_setup_services(hass: HomeAssistant) -> None:
    """Register integration services once."""
    if hass.services.has_service(DOMAIN, SERVICE_RECALCULATE_TODAY):
        return

    async def _handle_recalculate(call: ServiceCall) -> None:
        entry_id = call.data.get("entry_id")
        targets = []
        if entry_id:
            if entry_id in hass.data.get(DOMAIN, {}):
                targets.append(hass.data[DOMAIN][entry_id][DATA_COORDINATOR])
        else:
            for data in hass.data.get(DOMAIN, {}).values():
                targets.append(data[DATA_COORDINATOR])
        for coordinator in targets:
            await coordinator.async_recalculate_today()
            _LOGGER.info("OkoVision recalculate_today done for %s", coordinator.entry.entry_id)

    hass.services.async_register(
        DOMAIN, SERVICE_RECALCULATE_TODAY, _handle_recalculate, schema=SERVICE_SCHEMA
    )


async def async_unload_services(hass: HomeAssistant) -> None:
    """Remove services when last entry unloads."""
    if hass.services.has_service(DOMAIN, SERVICE_RECALCULATE_TODAY):
        hass.services.async_remove(DOMAIN, SERVICE_RECALCULATE_TODAY)

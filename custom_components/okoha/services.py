"""OkoHA services."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import DATA_COORDINATOR, DOMAIN

_LOGGER = logging.getLogger(__name__)

SERVICE_RECALCULATE_TODAY = "recalculate_today"
SERVICE_ADD_PELLET_DELIVERY = "add_pellet_delivery"
SERVICE_CLEAR_PELLET_DELIVERIES = "clear_pellet_deliveries"
SERVICE_MAINTENANCE_DONE = "maintenance_done"
SERVICE_RESET_DRIFT_REFERENCE = "reset_drift_reference"

SERVICE_SCHEMA = vol.Schema({vol.Optional("entry_id"): cv.string})

ADD_DELIVERY_SCHEMA = vol.Schema(
    {
        vol.Optional("entry_id"): cv.string,
        vol.Required("day"): cv.string,  # YYYY-MM-DD
        vol.Required("quantity_kg"): vol.All(vol.Coerce(float), vol.Range(min=0.1)),
        vol.Required("price_eur"): vol.All(vol.Coerce(float), vol.Range(min=0)),
    }
)


def _coordinators(hass: HomeAssistant, entry_id: str | None):
    if entry_id:
        if entry_id in hass.data.get(DOMAIN, {}):
            return [hass.data[DOMAIN][entry_id][DATA_COORDINATOR]]
        return []
    return [data[DATA_COORDINATOR] for data in hass.data.get(DOMAIN, {}).values()]


async def async_setup_services(hass: HomeAssistant) -> None:
    """Register integration services once."""
    if hass.services.has_service(DOMAIN, SERVICE_RECALCULATE_TODAY):
        return

    async def _handle_recalculate(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call.data.get("entry_id")):
            await coordinator.async_recalculate_today()
            _LOGGER.info("OkoHA recalculate_today done for %s", coordinator.entry.entry_id)

    async def _handle_add_delivery(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call.data.get("entry_id")):
            await coordinator.async_add_pellet_delivery(
                day=call.data["day"],
                quantity_kg=float(call.data["quantity_kg"]),
                price_eur=float(call.data["price_eur"]),
            )

    async def _handle_clear_deliveries(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call.data.get("entry_id")):
            await coordinator.async_clear_pellet_deliveries()

    async def _handle_maintenance_done(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call.data.get("entry_id")):
            await coordinator.async_maintenance_done()

    async def _handle_reset_drift_reference(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass, call.data.get("entry_id")):
            await coordinator.async_reset_drift_reference()

    hass.services.async_register(
        DOMAIN, SERVICE_RECALCULATE_TODAY, _handle_recalculate, schema=SERVICE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_ADD_PELLET_DELIVERY, _handle_add_delivery, schema=ADD_DELIVERY_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CLEAR_PELLET_DELIVERIES,
        _handle_clear_deliveries,
        schema=SERVICE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_MAINTENANCE_DONE,
        _handle_maintenance_done,
        schema=SERVICE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESET_DRIFT_REFERENCE,
        _handle_reset_drift_reference,
        schema=SERVICE_SCHEMA,
    )


async def async_unload_services(hass: HomeAssistant) -> None:
    """Remove services when last entry unloads."""
    for name in (
        SERVICE_RECALCULATE_TODAY,
        SERVICE_ADD_PELLET_DELIVERY,
        SERVICE_CLEAR_PELLET_DELIVERIES,
        SERVICE_MAINTENANCE_DONE,
        SERVICE_RESET_DRIFT_REFERENCE,
    ):
        if hass.services.has_service(DOMAIN, name):
            hass.services.async_remove(DOMAIN, name)

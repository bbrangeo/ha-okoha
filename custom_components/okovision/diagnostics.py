"""Diagnostics support for OkoVision."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DATA_COORDINATOR, DOMAIN


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    coordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    data = coordinator.data
    return {
        "sources": coordinator.source_entities,
        "calibration": coordinator.calibration(),
        "kpi": {
            "status": data.status_text,
            "hours_today": data.hours_today,
            "cycles_today": data.cycles_today,
            "pellets_kg_today": data.pellets_kg_today,
            "energy_kwh_today": data.energy_kwh_today,
            "dju_today": data.dju_today,
            "g_per_dju_m2": data.g_per_dju_m2,
        },
    }

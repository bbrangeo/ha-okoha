"""DataUpdateCoordinator for OkoVision KPIs from Modbus-backed HA entities."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .calc import (
    calculate_dju,
    calculate_energy_kwh,
    estimate_pellet_kg,
    grams_per_dju_m2,
    status_label,
    useful_power_kw,
)
from .const import (
    BOILER_STATUS_MAP,
    CONF_BOILER_STATE,
    CONF_BURNER_HOURS,
    CONF_BURNER_STARTS,
    CONF_MODULATION,
    CONF_OUTDOOR_TEMP,
    CONF_SCAN_INTERVAL,
    DEFAULT_EFFICIENCY,
    DEFAULT_KG_PER_HOUR,
    DEFAULT_NOMINAL_KW,
    DEFAULT_PCI,
    DEFAULT_SCAN_INTERVAL,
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

_LOGGER = logging.getLogger(__name__)


@dataclass
class DaySnapshot:
    """Counters frozen at local midnight for daily deltas."""

    day: date
    hours_base: float | None = None
    starts_base: float | None = None
    text_min: float | None = None
    text_max: float | None = None


@dataclass
class OkovisionData:
    """Latest computed KPIs."""

    status_text: str = "Inconnu"
    status_code: int | None = None
    modulation: float | None = None
    outdoor_temp: float | None = None
    power_kw: float = 0.0
    hours_today: float = 0.0
    cycles_today: float = 0.0
    pellets_kg_today: float = 0.0
    energy_kwh_today: float = 0.0
    dju_today: float | None = None
    text_min_today: float | None = None
    text_max_today: float | None = None
    g_per_dju_m2: float | None = None
    # J-1 archived at midnight
    hours_yesterday: float | None = None
    cycles_yesterday: float | None = None
    pellets_kg_yesterday: float | None = None
    energy_kwh_yesterday: float | None = None
    dju_yesterday: float | None = None
    text_min_yesterday: float | None = None
    text_max_yesterday: float | None = None
    last_reset: datetime | None = None
    extras: dict[str, Any] = field(default_factory=dict)


class OkovisionCoordinator(DataUpdateCoordinator[OkovisionData]):
    """Poll source entities and publish Okovision-style KPIs."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        interval = entry.options.get(
            CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        )
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self._day = DaySnapshot(day=dt_util.now().date())
        self._unsub_states: list[Any] = []
        self._unsub_midnight: Any = None
        self.data = OkovisionData()

    @property
    def source_entities(self) -> dict[str, str]:
        data = {**self.entry.data, **self.entry.options}
        return {
            CONF_BURNER_HOURS: data[CONF_BURNER_HOURS],
            CONF_BURNER_STARTS: data[CONF_BURNER_STARTS],
            CONF_OUTDOOR_TEMP: data[CONF_OUTDOOR_TEMP],
            CONF_MODULATION: data[CONF_MODULATION],
            CONF_BOILER_STATE: data[CONF_BOILER_STATE],
        }

    def calibration(self) -> dict[str, float]:
        opts = self.entry.options
        return {
            OPT_PCI: float(opts.get(OPT_PCI, DEFAULT_PCI)),
            OPT_EFFICIENCY: float(opts.get(OPT_EFFICIENCY, DEFAULT_EFFICIENCY)),
            OPT_TREF: float(opts.get(OPT_TREF, DEFAULT_TREF)),
            OPT_SURFACE: float(opts.get(OPT_SURFACE, DEFAULT_SURFACE_M2)),
            OPT_KG_PER_HOUR: float(opts.get(OPT_KG_PER_HOUR, DEFAULT_KG_PER_HOUR)),
            OPT_NOMINAL_KW: float(opts.get(OPT_NOMINAL_KW, DEFAULT_NOMINAL_KW)),
        }

    async def async_setup(self) -> None:
        """Wire state listeners and midnight rollover."""
        entities = list(self.source_entities.values())

        @callback
        def _on_state(_event: Any) -> None:
            self.hass.async_create_task(self.async_request_refresh())

        self._unsub_states.append(
            async_track_state_change_event(self.hass, entities, _on_state)
        )

        @callback
        def _on_midnight(_now: datetime) -> None:
            self.hass.async_create_task(self._async_roll_day())

        self._unsub_midnight = async_track_time_change(
            self.hass, _on_midnight, hour=0, minute=0, second=5
        )
        await self.async_config_entry_first_refresh()

    async def async_shutdown(self) -> None:
        for unsub in self._unsub_states:
            unsub()
        self._unsub_states.clear()
        if self._unsub_midnight:
            self._unsub_midnight()
            self._unsub_midnight = None

    def _float_state(self, entity_id: str) -> float | None:
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable", None):
            return None
        try:
            return float(state.state)
        except (TypeError, ValueError):
            return None

    def _ensure_day_bases(self, hours: float | None, starts: float | None, text: float | None) -> None:
        today = dt_util.now().date()
        if self._day.day != today:
            # Missed midnight listener — soft roll without archiving incomplete day
            self._day = DaySnapshot(day=today)

        if self._day.hours_base is None and hours is not None:
            self._day.hours_base = hours
        if self._day.starts_base is None and starts is not None:
            self._day.starts_base = starts
        if text is not None:
            self._day.text_min = text if self._day.text_min is None else min(self._day.text_min, text)
            self._day.text_max = text if self._day.text_max is None else max(self._day.text_max, text)

    async def _async_roll_day(self) -> None:
        """Archive today into yesterday and reset bases."""
        cal = self.calibration()
        sources = self.source_entities
        hours = self._float_state(sources[CONF_BURNER_HOURS])
        starts = self._float_state(sources[CONF_BURNER_STARTS])

        hours_today = 0.0
        cycles_today = 0.0
        if hours is not None and self._day.hours_base is not None:
            hours_today = max(0.0, hours - self._day.hours_base)
        if starts is not None and self._day.starts_base is not None:
            cycles_today = max(0.0, starts - self._day.starts_base)

        pellets = estimate_pellet_kg(hours_today, cal[OPT_KG_PER_HOUR])
        energy = calculate_energy_kwh(pellets, cal[OPT_PCI], cal[OPT_EFFICIENCY])
        dju = calculate_dju(cal[OPT_TREF], self._day.text_max, self._day.text_min)

        prev = self.data
        archived = OkovisionData(
            status_text=prev.status_text,
            status_code=prev.status_code,
            hours_yesterday=hours_today,
            cycles_yesterday=cycles_today,
            pellets_kg_yesterday=pellets,
            energy_kwh_yesterday=energy,
            dju_yesterday=dju,
            text_min_yesterday=self._day.text_min,
            text_max_yesterday=self._day.text_max,
            last_reset=dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0),
        )

        today = dt_util.now().date()
        self._day = DaySnapshot(
            day=today,
            hours_base=hours,
            starts_base=starts,
        )
        self.data = archived
        await self.async_request_refresh()

    async def _async_update_data(self) -> OkovisionData:
        cal = self.calibration()
        sources = self.source_entities

        hours = self._float_state(sources[CONF_BURNER_HOURS])
        starts = self._float_state(sources[CONF_BURNER_STARTS])
        text = self._float_state(sources[CONF_OUTDOOR_TEMP])
        mod = self._float_state(sources[CONF_MODULATION])
        code_raw = self._float_state(sources[CONF_BOILER_STATE])
        code = int(code_raw) if code_raw is not None else None

        self._ensure_day_bases(hours, starts, text)

        hours_today = 0.0
        cycles_today = 0.0
        if hours is not None and self._day.hours_base is not None:
            hours_today = max(0.0, hours - self._day.hours_base)
        if starts is not None and self._day.starts_base is not None:
            cycles_today = max(0.0, starts - self._day.starts_base)

        pellets = estimate_pellet_kg(hours_today, cal[OPT_KG_PER_HOUR])
        energy = calculate_energy_kwh(pellets, cal[OPT_PCI], cal[OPT_EFFICIENCY])
        dju = calculate_dju(cal[OPT_TREF], self._day.text_max, self._day.text_min)
        intensity = grams_per_dju_m2(pellets, dju or 0.0, cal[OPT_SURFACE])
        power = useful_power_kw(mod or 0.0, cal[OPT_NOMINAL_KW], cal[OPT_EFFICIENCY])

        prev = self.data
        return OkovisionData(
            status_text=status_label(code, BOILER_STATUS_MAP),
            status_code=code,
            modulation=mod,
            outdoor_temp=text,
            power_kw=power,
            hours_today=round(hours_today, 3),
            cycles_today=cycles_today,
            pellets_kg_today=pellets,
            energy_kwh_today=energy,
            dju_today=dju,
            text_min_today=self._day.text_min,
            text_max_today=self._day.text_max,
            g_per_dju_m2=intensity,
            hours_yesterday=prev.hours_yesterday,
            cycles_yesterday=prev.cycles_yesterday,
            pellets_kg_yesterday=prev.pellets_kg_yesterday,
            energy_kwh_yesterday=prev.energy_kwh_yesterday,
            dju_yesterday=prev.dju_yesterday,
            text_min_yesterday=prev.text_min_yesterday,
            text_max_yesterday=prev.text_max_yesterday,
            last_reset=prev.last_reset
            or dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0),
        )

    async def async_recalculate_today(self) -> None:
        """Force re-base of today's counters from current absolute values (keep day)."""
        sources = self.source_entities
        hours = self._float_state(sources[CONF_BURNER_HOURS])
        starts = self._float_state(sources[CONF_BURNER_STARTS])
        text = self._float_state(sources[CONF_OUTDOOR_TEMP])
        # Re-anchor bases to "now" zeros today's deltas — used after calibration change
        # For true recalculate of completed days we'd need history; v0.1 resets today only.
        today = dt_util.now().date()
        self._day = DaySnapshot(
            day=today,
            hours_base=hours,
            starts_base=starts,
            text_min=text,
            text_max=text,
        )
        await self.async_request_refresh()

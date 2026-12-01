"""DataUpdateCoordinator for OkoHA KPIs from Modbus-backed HA entities."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .calc import (
    PelletDelivery,
    calculate_dju,
    calculate_energy_kwh,
    cost_eur,
    estimate_pellet_kg,
    fifo_price_eur_per_kg,
    grams_per_dju_m2,
    price_eur_per_kwh,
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
STORAGE_VERSION = 1  # additive JSON ledger; keep 1 to avoid Store migrate hook


@dataclass
class DaySnapshot:
    """Counters frozen at local midnight for daily deltas."""

    day: date
    hours_base: float | None = None
    starts_base: float | None = None
    text_min: float | None = None
    text_max: float | None = None


@dataclass
class OkohaData:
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
    hours_yesterday: float | None = None
    cycles_yesterday: float | None = None
    pellets_kg_yesterday: float | None = None
    energy_kwh_yesterday: float | None = None
    dju_yesterday: float | None = None
    text_min_yesterday: float | None = None
    text_max_yesterday: float | None = None
    # Cumulatives + FIFO pricing (okovision-ha-api §4)
    cumul_kg: float = 0.0
    cumul_kwh: float = 0.0
    cumul_cycles: float = 0.0
    cumul_cost_eur: float | None = None
    price_eur_per_kg: float | None = None
    price_eur_per_kwh: float | None = None
    cost_eur_today: float | None = None
    last_reset: datetime | None = None
    extras: dict[str, Any] = field(default_factory=dict)


class OkohaCoordinator(DataUpdateCoordinator[OkohaData]):
    """Poll source entities and publish OkoHA-style KPIs."""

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
        self._store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._deliveries: list[PelletDelivery] = []
        self._cumul_kg_before_today = 0.0
        self._cumul_kwh_before_today = 0.0
        self._cumul_cycles_before_today = 0.0
        self._cumul_cost_before_today = 0.0
        self._next_delivery_id = 1
        self._unsub_states: list[Any] = []
        self._unsub_midnight: Any = None
        self.data = OkohaData()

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
        """Restore persisted day, wire listeners, first refresh."""
        await self._async_restore_or_bootstrap()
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
        await self._async_persist()

    async def async_shutdown(self) -> None:
        await self._async_persist()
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

    @staticmethod
    def _local_midnight(now: datetime | None = None) -> datetime:
        now = now or dt_util.now()
        return now.replace(hour=0, minute=0, second=0, microsecond=0)

    def _load_ledger_from_store(self, stored: dict[str, Any] | None) -> None:
        """Restore deliveries + cumulative totals (okovision-ha-api §4)."""
        stored = stored or {}
        deliveries: list[PelletDelivery] = []
        for raw in stored.get("deliveries") or []:
            try:
                deliveries.append(
                    PelletDelivery(
                        id=int(raw["id"]),
                        day=str(raw["day"]),
                        quantity_kg=float(raw["quantity_kg"]),
                        price_eur=float(raw["price_eur"]),
                    )
                )
            except (KeyError, TypeError, ValueError):
                _LOGGER.warning("Skipping invalid pellet delivery: %s", raw)
        self._deliveries = deliveries
        self._next_delivery_id = int(
            stored.get("next_delivery_id")
            or (max((d.id for d in deliveries), default=0) + 1)
        )
        self._cumul_kg_before_today = float(stored.get("cumul_kg_before_today") or 0.0)
        self._cumul_kwh_before_today = float(stored.get("cumul_kwh_before_today") or 0.0)
        self._cumul_cycles_before_today = float(
            stored.get("cumul_cycles_before_today") or 0.0
        )
        self._cumul_cost_before_today = float(
            stored.get("cumul_cost_before_today") or 0.0
        )

    async def _async_restore_or_bootstrap(self) -> None:
        """Load Store ledger + day snapshot, else reconstruct bases from recorder."""
        today = dt_util.now().date()
        stored = await self._store.async_load()
        self._load_ledger_from_store(stored)

        y = (stored or {}).get("yesterday") or {}
        yesterday_kwargs = {
            "hours_yesterday": y.get("hours"),
            "cycles_yesterday": y.get("cycles"),
            "pellets_kg_yesterday": y.get("pellets"),
            "energy_kwh_yesterday": y.get("energy"),
            "dju_yesterday": y.get("dju"),
            "text_min_yesterday": y.get("text_min"),
            "text_max_yesterday": y.get("text_max"),
            "last_reset": self._local_midnight(),
        }

        if stored and stored.get("day") == today.isoformat():
            self._day = DaySnapshot(
                day=today,
                hours_base=stored.get("hours_base"),
                starts_base=stored.get("starts_base"),
                text_min=stored.get("text_min"),
                text_max=stored.get("text_max"),
            )
            self.data = OkohaData(**yesterday_kwargs)
            _LOGGER.debug("Restored day snapshot from store: %s", self._day)
            return

        # New day or first run: bootstrap from recorder so restart mid-day keeps deltas
        sources = self.source_entities
        midnight = self._local_midnight()
        hours_base = await self._async_state_at(sources[CONF_BURNER_HOURS], midnight)
        starts_base = await self._async_state_at(sources[CONF_BURNER_STARTS], midnight)
        text_min, text_max = await self._async_extremes_since(
            sources[CONF_OUTDOOR_TEMP], midnight
        )
        if hours_base is None:
            hours_base = self._float_state(sources[CONF_BURNER_HOURS])
        if starts_base is None:
            starts_base = self._float_state(sources[CONF_BURNER_STARTS])
        live_text = self._float_state(sources[CONF_OUTDOOR_TEMP])
        if text_min is None:
            text_min = live_text
        if text_max is None:
            text_max = live_text

        self._day = DaySnapshot(
            day=today,
            hours_base=hours_base,
            starts_base=starts_base,
            text_min=text_min,
            text_max=text_max,
        )
        self.data = OkohaData(**yesterday_kwargs)
        _LOGGER.info(
            "Bootstrapped day bases hours=%s starts=%s text=[%s,%s]",
            hours_base,
            starts_base,
            text_min,
            text_max,
        )

    async def _async_state_at(self, entity_id: str, when: datetime) -> float | None:
        """Best-effort entity value at/just before `when` via recorder."""
        try:
            from homeassistant.components.recorder import get_instance, history
        except ImportError:
            return None

        start = when - timedelta(hours=12)
        end = when + timedelta(minutes=2)

        def _query() -> Any:
            return history.get_significant_states(
                self.hass,
                start,
                end,
                [entity_id],
                significant_changes_only=False,
            )

        try:
            result = await get_instance(self.hass).async_add_executor_job(_query)
        except Exception:  # noqa: BLE001 — recorder may be unavailable
            _LOGGER.debug("Recorder state_at failed for %s", entity_id, exc_info=True)
            return None

        states = (result or {}).get(entity_id) or []
        chosen = None
        for st in states:
            ts = st.last_changed if st.last_changed else st.last_updated
            if ts is None:
                continue
            if dt_util.as_local(ts) <= when:
                chosen = st
            else:
                break
        if chosen is None and states:
            # no sample before midnight — use first after
            chosen = states[0]
        if chosen is None:
            return None
        try:
            return float(chosen.state)
        except (TypeError, ValueError):
            return None

    async def _async_extremes_since(
        self, entity_id: str, start: datetime
    ) -> tuple[float | None, float | None]:
        """Min/max of entity since start (recorder)."""
        try:
            from homeassistant.components.recorder import get_instance, history
        except ImportError:
            return None, None

        end = dt_util.now()

        def _query() -> Any:
            return history.get_significant_states(
                self.hass,
                start,
                end,
                [entity_id],
                significant_changes_only=False,
            )

        try:
            result = await get_instance(self.hass).async_add_executor_job(_query)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Recorder extremes failed for %s", entity_id, exc_info=True)
            return None, None

        states = (result or {}).get(entity_id) or []
        values: list[float] = []
        for st in states:
            try:
                values.append(float(st.state))
            except (TypeError, ValueError):
                continue
        if not values:
            return None, None
        return min(values), max(values)

    async def _async_persist(self) -> None:
        payload = {
            "day": self._day.day.isoformat(),
            "hours_base": self._day.hours_base,
            "starts_base": self._day.starts_base,
            "text_min": self._day.text_min,
            "text_max": self._day.text_max,
            "yesterday": {
                "hours": self.data.hours_yesterday,
                "cycles": self.data.cycles_yesterday,
                "pellets": self.data.pellets_kg_yesterday,
                "energy": self.data.energy_kwh_yesterday,
                "dju": self.data.dju_yesterday,
                "text_min": self.data.text_min_yesterday,
                "text_max": self.data.text_max_yesterday,
            },
            "cumul_kg_before_today": self._cumul_kg_before_today,
            "cumul_kwh_before_today": self._cumul_kwh_before_today,
            "cumul_cycles_before_today": self._cumul_cycles_before_today,
            "cumul_cost_before_today": self._cumul_cost_before_today,
            "next_delivery_id": self._next_delivery_id,
            "deliveries": [
                {
                    "id": d.id,
                    "day": d.day,
                    "quantity_kg": d.quantity_kg,
                    "price_eur": d.price_eur,
                }
                for d in self._deliveries
            ],
        }
        await self._store.async_save(payload)

    def _pricing_for(self, cumul_kg: float, pellets_today: float, cal: dict[str, float]):
        """FIFO unit prices + costs for current cumulative kg."""
        price_kg = fifo_price_eur_per_kg(cumul_kg, self._deliveries)
        price_kwh = price_eur_per_kwh(price_kg, cal[OPT_PCI], cal[OPT_EFFICIENCY])
        cost_today = cost_eur(pellets_today, price_kg)
        cumul_cost = None
        if cost_today is not None:
            cumul_cost = round(self._cumul_cost_before_today + cost_today, 2)
        elif self._cumul_cost_before_today:
            cumul_cost = round(self._cumul_cost_before_today, 2)
        return price_kg, price_kwh, cost_today, cumul_cost

    def _ensure_day_bases(
        self, hours: float | None, starts: float | None, text: float | None
    ) -> None:
        today = dt_util.now().date()
        if self._day.day != today:
            # Missed midnight listener — soft roll without full archive
            self._day = DaySnapshot(
                day=today,
                hours_base=hours,
                starts_base=starts,
                text_min=text,
                text_max=text,
            )
            return

        if self._day.hours_base is None and hours is not None:
            self._day.hours_base = hours
        if self._day.starts_base is None and starts is not None:
            self._day.starts_base = starts
        if text is not None:
            self._day.text_min = (
                text if self._day.text_min is None else min(self._day.text_min, text)
            )
            self._day.text_max = (
                text if self._day.text_max is None else max(self._day.text_max, text)
            )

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
        cumul_kg = self._cumul_kg_before_today + pellets
        price_kg, price_kwh, cost_today, _cumul_cost = self._pricing_for(
            cumul_kg, pellets, cal
        )

        # Fold completed day into cumulative ledger
        self._cumul_kg_before_today = round(self._cumul_kg_before_today + pellets, 2)
        self._cumul_kwh_before_today = round(self._cumul_kwh_before_today + energy, 2)
        self._cumul_cycles_before_today = round(
            self._cumul_cycles_before_today + cycles_today, 2
        )
        if cost_today is not None:
            self._cumul_cost_before_today = round(
                self._cumul_cost_before_today + cost_today, 2
            )

        prev = self.data
        archived = OkohaData(
            status_text=prev.status_text,
            status_code=prev.status_code,
            hours_yesterday=hours_today,
            cycles_yesterday=cycles_today,
            pellets_kg_yesterday=pellets,
            energy_kwh_yesterday=energy,
            dju_yesterday=dju,
            text_min_yesterday=self._day.text_min,
            text_max_yesterday=self._day.text_max,
            cumul_kg=self._cumul_kg_before_today,
            cumul_kwh=self._cumul_kwh_before_today,
            cumul_cycles=self._cumul_cycles_before_today,
            cumul_cost_eur=self._cumul_cost_before_today or None,
            price_eur_per_kg=price_kg,
            price_eur_per_kwh=price_kwh,
            cost_eur_today=None,
            last_reset=self._local_midnight(),
        )

        today = dt_util.now().date()
        self._day = DaySnapshot(
            day=today,
            hours_base=hours,
            starts_base=starts,
        )
        self.data = archived
        await self._async_persist()
        await self.async_request_refresh()

    async def _async_update_data(self) -> OkohaData:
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

        cumul_kg = round(self._cumul_kg_before_today + pellets, 2)
        cumul_kwh = round(self._cumul_kwh_before_today + energy, 2)
        cumul_cycles = round(self._cumul_cycles_before_today + cycles_today, 2)
        price_kg, price_kwh, cost_today, cumul_cost = self._pricing_for(
            cumul_kg, pellets, cal
        )

        prev = self.data
        data = OkohaData(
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
            cumul_kg=cumul_kg,
            cumul_kwh=cumul_kwh,
            cumul_cycles=cumul_cycles,
            cumul_cost_eur=cumul_cost,
            price_eur_per_kg=price_kg,
            price_eur_per_kwh=price_kwh,
            cost_eur_today=cost_today,
            last_reset=prev.last_reset or self._local_midnight(),
        )
        self.hass.async_create_task(self._async_persist())
        return data

    async def async_recalculate_today(self) -> None:
        """Rebuild today's bases from recorder since local midnight (keep ledger)."""
        # Preserve deliveries / cumuls; only rebuild day bases
        ledger = {
            "deliveries": [
                {
                    "id": d.id,
                    "day": d.day,
                    "quantity_kg": d.quantity_kg,
                    "price_eur": d.price_eur,
                }
                for d in self._deliveries
            ],
            "next_delivery_id": self._next_delivery_id,
            "cumul_kg_before_today": self._cumul_kg_before_today,
            "cumul_kwh_before_today": self._cumul_kwh_before_today,
            "cumul_cycles_before_today": self._cumul_cycles_before_today,
            "cumul_cost_before_today": self._cumul_cost_before_today,
            "yesterday": {
                "hours": self.data.hours_yesterday,
                "cycles": self.data.cycles_yesterday,
                "pellets": self.data.pellets_kg_yesterday,
                "energy": self.data.energy_kwh_yesterday,
                "dju": self.data.dju_yesterday,
                "text_min": self.data.text_min_yesterday,
                "text_max": self.data.text_max_yesterday,
            },
        }
        self._day = DaySnapshot(day=date.min)
        # Force bootstrap path while reinjecting ledger
        await self._store.async_save(ledger)
        await self._async_restore_or_bootstrap()
        await self._async_persist()
        await self.async_request_refresh()

    async def async_add_pellet_delivery(
        self, day: str, quantity_kg: float, price_eur: float
    ) -> PelletDelivery:
        """Register a pellet delivery (total invoice price) for FIFO pricing."""
        delivery = PelletDelivery(
            id=self._next_delivery_id,
            day=day,
            quantity_kg=quantity_kg,
            price_eur=price_eur,
        )
        self._next_delivery_id += 1
        self._deliveries.append(delivery)
        await self._async_persist()
        await self.async_request_refresh()
        _LOGGER.info(
            "Added pellet delivery id=%s day=%s qty=%s price=%s",
            delivery.id,
            day,
            quantity_kg,
            price_eur,
        )
        return delivery

    async def async_clear_pellet_deliveries(self) -> None:
        """Remove all FIFO deliveries (keeps cumulative consumption)."""
        self._deliveries = []
        self._next_delivery_id = 1
        await self._async_persist()
        await self.async_request_refresh()

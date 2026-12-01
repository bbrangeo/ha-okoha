"""OkoHA KPI sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CURRENCY_EURO,
    UnitOfEnergy,
    UnitOfMass,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_NAME,
    DATA_COORDINATOR,
    DEVICE_MANUFACTURER,
    DEVICE_MODEL,
    DOMAIN,
)
from .coordinator import OkohaCoordinator, OkohaData


@dataclass(frozen=True, kw_only=True)
class OkohaSensorDescription(SensorEntityDescription):
    """Sensor description with value extractor."""

    value_fn: Callable[[OkohaData], Any]
    last_reset_fn: Callable[[OkohaData], datetime | None] | None = None


SENSORS: tuple[OkohaSensorDescription, ...] = (
    OkohaSensorDescription(
        key="status_text",
        translation_key="status_text",
        icon="mdi:state-machine",
        value_fn=lambda d: d.status_text,
    ),
    OkohaSensorDescription(
        key="power_kw",
        translation_key="power_kw",
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:lightning-bolt",
        value_fn=lambda d: d.power_kw,
    ),
    OkohaSensorDescription(
        key="hours_today",
        translation_key="hours_today",
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:timer-outline",
        value_fn=lambda d: d.hours_today,
        last_reset_fn=lambda d: d.last_reset,
    ),
    OkohaSensorDescription(
        key="cycles_today",
        translation_key="cycles_today",
        state_class=SensorStateClass.TOTAL,
        icon="mdi:sync",
        value_fn=lambda d: d.cycles_today,
        last_reset_fn=lambda d: d.last_reset,
    ),
    OkohaSensorDescription(
        key="pellets_kg_today",
        translation_key="pellets_kg_today",
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:sack",
        value_fn=lambda d: d.pellets_kg_today,
        last_reset_fn=lambda d: d.last_reset,
    ),
    OkohaSensorDescription(
        key="energy_kwh_today",
        translation_key="energy_kwh_today",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:fire",
        value_fn=lambda d: d.energy_kwh_today,
        last_reset_fn=lambda d: d.last_reset,
    ),
    OkohaSensorDescription(
        key="dju_today",
        translation_key="dju_today",
        native_unit_of_measurement="DJU",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:snowflake-thermometer",
        value_fn=lambda d: d.dju_today,
    ),
    OkohaSensorDescription(
        key="g_per_dju_m2",
        translation_key="g_per_dju_m2",
        native_unit_of_measurement="g/DJU/m²",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:home-analytics",
        value_fn=lambda d: d.g_per_dju_m2,
    ),
    OkohaSensorDescription(
        key="text_min_today",
        translation_key="text_min_today",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.text_min_today,
    ),
    OkohaSensorDescription(
        key="text_max_today",
        translation_key="text_max_today",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.text_max_today,
    ),
    OkohaSensorDescription(
        key="pellets_kg_yesterday",
        translation_key="pellets_kg_yesterday",
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:sack",
        value_fn=lambda d: d.pellets_kg_yesterday,
    ),
    OkohaSensorDescription(
        key="energy_kwh_yesterday",
        translation_key="energy_kwh_yesterday",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:fire",
        value_fn=lambda d: d.energy_kwh_yesterday,
    ),
    OkohaSensorDescription(
        key="cycles_yesterday",
        translation_key="cycles_yesterday",
        state_class=SensorStateClass.TOTAL,
        icon="mdi:sync",
        value_fn=lambda d: d.cycles_yesterday,
    ),
    OkohaSensorDescription(
        key="dju_yesterday",
        translation_key="dju_yesterday",
        native_unit_of_measurement="DJU",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:snowflake-thermometer",
        value_fn=lambda d: d.dju_yesterday,
    ),
    OkohaSensorDescription(
        key="cumul_kg",
        translation_key="cumul_kg",
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:sack",
        value_fn=lambda d: d.cumul_kg,
    ),
    OkohaSensorDescription(
        key="cumul_kwh",
        translation_key="cumul_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:fire",
        value_fn=lambda d: d.cumul_kwh,
    ),
    OkohaSensorDescription(
        key="cumul_cycles",
        translation_key="cumul_cycles",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:sync",
        value_fn=lambda d: d.cumul_cycles,
    ),
    OkohaSensorDescription(
        key="cumul_cost_eur",
        translation_key="cumul_cost_eur",
        native_unit_of_measurement=CURRENCY_EURO,
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:cash",
        value_fn=lambda d: d.cumul_cost_eur,
    ),
    OkohaSensorDescription(
        key="price_eur_per_kg",
        translation_key="price_eur_per_kg",
        native_unit_of_measurement=f"{CURRENCY_EURO}/kg",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:tag",
        value_fn=lambda d: d.price_eur_per_kg,
    ),
    OkohaSensorDescription(
        key="price_eur_per_kwh",
        translation_key="price_eur_per_kwh",
        native_unit_of_measurement=f"{CURRENCY_EURO}/{UnitOfEnergy.KILO_WATT_HOUR}",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:tag-outline",
        value_fn=lambda d: d.price_eur_per_kwh,
    ),
    OkohaSensorDescription(
        key="cost_eur_today",
        translation_key="cost_eur_today",
        native_unit_of_measurement=CURRENCY_EURO,
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:cash-clock",
        value_fn=lambda d: d.cost_eur_today,
        last_reset_fn=lambda d: d.last_reset,
    ),
    OkohaSensorDescription(
        key="diagnosis",
        translation_key="diagnosis",
        icon="mdi:stethoscope",
        value_fn=lambda d: d.diagnosis.status,
    ),
    OkohaSensorDescription(
        key="starts_per_day",
        translation_key="starts_per_day",
        native_unit_of_measurement="1/d",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:restart",
        value_fn=lambda d: d.diagnosis.starts_per_day,
    ),
    OkohaSensorDescription(
        key="runtime_per_start",
        translation_key="runtime_per_start",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:timer-sand",
        value_fn=lambda d: d.diagnosis.runtime_per_start_min,
    ),
    OkohaSensorDescription(
        key="hours_since_maintenance",
        translation_key="hours_since_maintenance",
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:wrench-clock",
        value_fn=lambda d: d.diagnosis.hours_since_maintenance,
    ),
    OkohaSensorDescription(
        key="drift_index",
        translation_key="drift_index",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:chart-timeline-variant",
        value_fn=lambda d: d.drift.index,
    ),
    OkohaSensorDescription(
        key="anomaly_score",
        translation_key="anomaly_score",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:brain",
        value_fn=lambda d: d.drift.anomaly_score,
    ),
    OkohaSensorDescription(
        key="drift_forecast_7d",
        translation_key="drift_forecast_7d",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:chart-line",
        value_fn=lambda d: d.drift.forecast_7d,
    ),
    OkohaSensorDescription(
        key="drift_forecast_14d",
        translation_key="drift_forecast_14d",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:chart-areaspline",
        value_fn=lambda d: d.drift.forecast_14d,
    ),
    OkohaSensorDescription(
        key="days_to_threshold",
        translation_key="days_to_threshold",
        native_unit_of_measurement="d",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:timer-alert-outline",
        value_fn=lambda d: d.drift.days_to_threshold,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: OkohaCoordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    async_add_entities(OkohaSensor(coordinator, entry, desc) for desc in SENSORS)


class OkohaSensor(CoordinatorEntity[OkohaCoordinator], SensorEntity):
    """KPI sensor backed by the coordinator."""

    entity_description: OkohaSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: OkohaCoordinator,
        entry: ConfigEntry,
        description: OkohaSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        name = entry.data.get(CONF_NAME, "OkoHA")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=name,
            manufacturer=DEVICE_MANUFACTURER,
            model=DEVICE_MODEL,
        )

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        key = self.entity_description.key
        if key == "diagnosis":
            diag = self.coordinator.data.diagnosis
            return {
                "status_label": diag.status_label,
                "summary": diag.summary,
                "messages": diag.messages,
                "findings": diag.findings,
                "problem": diag.problem,
                "starts_per_day": diag.starts_per_day,
                "runtime_per_start_min": diag.runtime_per_start_min,
                "hours_since_maintenance": diag.hours_since_maintenance,
                "days_since_maintenance": diag.days_since_maintenance,
                "flow_deficit_k": diag.flow_deficit_k,
                "sun_days": diag.sun_days,
            }
        if key == "drift_index":
            drift = self.coordinator.data.drift
            return {
                "status": drift.status,
                "status_label": drift.status_label,
                "summary": drift.summary,
                "index_closed": drift.index_closed,
                "anomaly_score": drift.anomaly_score,
                "anomaly_triggered": drift.anomaly_triggered,
                "anomaly_live": drift.anomaly_live,
                "forecast_7d": drift.forecast_7d,
                "forecast_14d": drift.forecast_14d,
                "days_to_threshold": drift.days_to_threshold,
                "history": drift.history,
                "forecast": drift.forecast,
                "problem": drift.problem,
                "samples": drift.samples,
                "closed_samples": drift.closed_samples,
                "components": drift.components,
                "components_detail": drift.components_detail,
            }
        return None

    @property
    def last_reset(self) -> datetime | None:
        if self.entity_description.last_reset_fn is None:
            return None
        return self.entity_description.last_reset_fn(self.coordinator.data)

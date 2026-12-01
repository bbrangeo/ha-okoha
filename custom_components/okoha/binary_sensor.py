"""OkoHA binary sensors (diagnosis problem flag)."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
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
from .coordinator import OkohaCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: OkohaCoordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    async_add_entities(
        [
            OkohaDiagnosisProblemSensor(coordinator, entry),
            OkohaDriftAnomalySensor(coordinator, entry),
        ]
    )


class _OkohaBinaryBase(CoordinatorEntity[OkohaCoordinator], BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(
        self, coordinator: OkohaCoordinator, entry: ConfigEntry, key: str
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        name = entry.data.get(CONF_NAME, "OkoHA")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=name,
            manufacturer=DEVICE_MANUFACTURER,
            model=DEVICE_MODEL,
        )


class OkohaDiagnosisProblemSensor(_OkohaBinaryBase):
    """on when diagnosis status is maintenance_due or worse."""

    _attr_translation_key = "diagnosis_problem"
    _attr_icon = "mdi:alert-circle"

    def __init__(self, coordinator: OkohaCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "diagnosis_problem")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data.diagnosis.problem)


class OkohaDriftAnomalySensor(_OkohaBinaryBase):
    """on when River drift engine raises alert/fault."""

    _attr_translation_key = "drift_anomaly"
    _attr_icon = "mdi:chart-bell-curve-cumulative"

    def __init__(self, coordinator: OkohaCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "drift_anomaly")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data.drift.problem)

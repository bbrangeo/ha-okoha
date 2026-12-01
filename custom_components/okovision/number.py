"""Calibration number entities stored in config entry options."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfPower, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_NAME,
    DATA_COORDINATOR,
    DEFAULT_EFFICIENCY,
    DEFAULT_KG_PER_HOUR,
    DEFAULT_NOMINAL_KW,
    DEFAULT_PCI,
    DEFAULT_SURFACE_M2,
    DEFAULT_TREF,
    DEVICE_MANUFACTURER,
    DEVICE_MODEL,
    DOMAIN,
    OPT_EFFICIENCY,
    OPT_KG_PER_HOUR,
    OPT_NOMINAL_KW,
    OPT_PCI,
    OPT_SURFACE,
    OPT_TREF,
)
from .coordinator import OkovisionCoordinator


@dataclass(frozen=True, kw_only=True)
class OkovisionNumberDescription(NumberEntityDescription):
    """Number tied to an options key."""

    option_key: str
    default: float


NUMBERS: tuple[OkovisionNumberDescription, ...] = (
    OkovisionNumberDescription(
        key="pci",
        translation_key="pci",
        option_key=OPT_PCI,
        default=DEFAULT_PCI,
        native_min_value=3.5,
        native_max_value=6.0,
        native_step=0.05,
        native_unit_of_measurement="kWh/kg",
        mode=NumberMode.BOX,
        icon="mdi:molecule",
    ),
    OkovisionNumberDescription(
        key="efficiency",
        translation_key="efficiency",
        option_key=OPT_EFFICIENCY,
        default=DEFAULT_EFFICIENCY,
        native_min_value=70,
        native_max_value=100,
        native_step=0.5,
        native_unit_of_measurement="%",
        mode=NumberMode.BOX,
        icon="mdi:percent-outline",
    ),
    OkovisionNumberDescription(
        key="tref",
        translation_key="tref",
        option_key=OPT_TREF,
        default=DEFAULT_TREF,
        native_min_value=15,
        native_max_value=22,
        native_step=0.5,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        mode=NumberMode.BOX,
        icon="mdi:thermometer-lines",
        device_class=None,
    ),
    OkovisionNumberDescription(
        key="surface",
        translation_key="surface",
        option_key=OPT_SURFACE,
        default=DEFAULT_SURFACE_M2,
        native_min_value=40,
        native_max_value=400,
        native_step=1,
        native_unit_of_measurement="m²",
        mode=NumberMode.BOX,
        icon="mdi:floor-plan",
    ),
    OkovisionNumberDescription(
        key="kg_per_hour",
        translation_key="kg_per_hour",
        option_key=OPT_KG_PER_HOUR,
        default=DEFAULT_KG_PER_HOUR,
        native_min_value=0.3,
        native_max_value=5.0,
        native_step=0.05,
        native_unit_of_measurement="kg/h",
        mode=NumberMode.BOX,
        icon="mdi:weight-kilogram",
    ),
    OkovisionNumberDescription(
        key="nominal_kw",
        translation_key="nominal_kw",
        option_key=OPT_NOMINAL_KW,
        default=DEFAULT_NOMINAL_KW,
        native_min_value=5,
        native_max_value=32,
        native_step=0.5,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        mode=NumberMode.BOX,
        icon="mdi:flash",
        device_class=None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: OkovisionCoordinator = hass.data[DOMAIN][entry.entry_id][DATA_COORDINATOR]
    async_add_entities(OkovisionNumber(coordinator, entry, desc) for desc in NUMBERS)


class OkovisionNumber(NumberEntity):
    """Calibration value persisted in config entry options."""

    entity_description: OkovisionNumberDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: OkovisionCoordinator,
        entry: ConfigEntry,
        description: OkovisionNumberDescription,
    ) -> None:
        self.coordinator = coordinator
        self.entry = entry
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        name = entry.data.get(CONF_NAME, "OkoVision")
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=name,
            manufacturer=DEVICE_MANUFACTURER,
            model=DEVICE_MODEL,
        )

    @property
    def native_value(self) -> float:
        return float(
            self.entry.options.get(
                self.entity_description.option_key, self.entity_description.default
            )
        )

    async def async_set_native_value(self, value: float) -> None:
        new_options = {**self.entry.options, self.entity_description.option_key: value}
        self.hass.config_entries.async_update_entry(self.entry, options=new_options)
        await self.coordinator.async_request_refresh()
        self.async_write_ha_state()

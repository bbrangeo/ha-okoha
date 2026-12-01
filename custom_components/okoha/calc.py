"""Pure KPI formulas ported from okovision evol/evolution + nicouchot FIFO pricing."""

from __future__ import annotations

from dataclasses import dataclass


def round2(value: float) -> float:
    """Round to 2 decimals with float safety."""
    return round(value + 1e-12, 2)


def round4(value: float) -> float:
    """Round to 4 decimals (price sensors)."""
    return round(value + 1e-12, 4)


@dataclass(frozen=True)
class PelletDelivery:
    """One pellet delivery / silo fill (Okovision PELLET event).

    ``price_eur`` is the **total** invoice for ``quantity_kg`` (not €/kg).
    """

    id: int
    day: str  # YYYY-MM-DD
    quantity_kg: float
    price_eur: float


def calculate_dju(tref: float, t_max: float | None, t_min: float | None) -> float | None:
    """DJU méthode classique: max(0, Tref - (Tmax+Tmin)/2)."""
    if t_max is None or t_min is None:
        return None
    return round2(max(0.0, tref - (t_max + t_min) / 2.0))


def energy_per_kg(pci: float, efficiency_pct: float) -> float:
    """Useful kWh per kg of pellets."""
    if pci <= 0 or efficiency_pct <= 0 or efficiency_pct > 100:
        raise ValueError("Invalid energy parameters")
    return pci * efficiency_pct / 100.0


def calculate_energy_kwh(consumption_kg: float, pci: float, efficiency_pct: float) -> float:
    """conso_kwh = kg × PCI × (η/100) — same as evol/evolution energy.ts."""
    return round2(consumption_kg * energy_per_kg(pci, efficiency_pct))


def estimate_pellet_kg(burner_hours: float, kg_per_hour: float) -> float:
    """Estimate pellet mass from burner runtime (Modbus has no feed-screw counter)."""
    return round2(max(0.0, burner_hours) * max(0.0, kg_per_hour))


def useful_power_kw(modulation_pct: float, nominal_kw: float, efficiency_pct: float) -> float:
    """Instant useful thermal power from modulation."""
    if modulation_pct <= 0:
        return 0.0
    return round2(nominal_kw * (modulation_pct / 100.0) * (efficiency_pct / 100.0))


def grams_per_dju_m2(consumption_kg: float, dju: float, surface_m2: float) -> float | None:
    """OkoHA intensity: g / DJU / m²."""
    if dju <= 0 or surface_m2 <= 0:
        return None
    return round2((consumption_kg * 1000.0) / dju / surface_m2)


def status_label(code: int | None, mapping: dict[int, str]) -> str:
    """Human-readable boiler FA status (Modbus FA State / pe1.L_state)."""
    if code is None:
        return "Inconnu"
    if code in mapping:
        return mapping[code]
    # HomeAutomation V2.08: codes 13..99 are Off / standby
    if 13 <= code <= 99:
        return "Attente"
    return f"Inconnu ({code})"


def fifo_price_eur_per_kg(
    cumul_kg: float, deliveries: list[PelletDelivery]
) -> float | None:
    """Active lot €/kg from cumulative consumption (nicouchot / energy.ts FIFO).

    Deliveries are sorted by day then id. Running ``supplied`` quantity is compared
    to ``cumul_kg``: the first lot where ``cumul_kg <= supplied`` sets the unit price
    ``price_eur / quantity_kg``.
    """
    if cumul_kg < 0 or not deliveries:
        return None
    lots = sorted(deliveries, key=lambda d: (d.day, d.id))
    supplied = 0.0
    last_unit: float | None = None
    for lot in lots:
        if lot.quantity_kg <= 0:
            continue
        unit = lot.price_eur / lot.quantity_kg if lot.price_eur > 0 else None
        if unit is not None:
            last_unit = unit
        supplied += lot.quantity_kg
        if cumul_kg <= supplied + 1e-9:
            return round4(unit) if unit is not None else None
    return round4(last_unit) if last_unit is not None else None


def price_eur_per_kwh(
    price_eur_per_kg: float | None, pci: float, efficiency_pct: float
) -> float | None:
    """prix_kwh = prix_kg / (PCI × η/100)."""
    if price_eur_per_kg is None:
        return None
    epk = energy_per_kg(pci, efficiency_pct)
    if epk <= 0:
        return None
    return round4(price_eur_per_kg / epk)


def cost_eur(consumption_kg: float, price_eur_per_kg: float | None) -> float | None:
    """Daily or incremental cost: kg × prix_kg."""
    if price_eur_per_kg is None:
        return None
    return round2(max(0.0, consumption_kg) * price_eur_per_kg)

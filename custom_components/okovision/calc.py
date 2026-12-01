"""Pure KPI formulas ported from okovision evol/evolution energy/daily indicators."""

from __future__ import annotations


def round2(value: float) -> float:
    """Round to 2 decimals with float safety."""
    return round(value + 1e-12, 2)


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
    """Okovision-style intensity: g / DJU / m²."""
    if dju <= 0 or surface_m2 <= 0:
        return None
    return round2((consumption_kg * 1000.0) / dju / surface_m2)


def status_label(code: int | None, mapping: dict[int, str]) -> str:
    """Human-readable boiler FA status."""
    if code is None:
        return "Inconnu"
    return mapping.get(code, f"Inconnu ({code})")

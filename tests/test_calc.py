"""Unit tests for OkoHA KPI formulas (no Home Assistant install required)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CC = ROOT / "custom_components" / "okoha"


def _load(name: str, path: Path):
    import sys

    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    # dataclasses need the module registered before exec (Python 3.14+)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


calc = _load("okoha_calc", CC / "calc.py")
const = _load("okoha_const", CC / "const.py")


def test_dju_classic():
    assert calc.calculate_dju(19, 10, 0) == 14.0
    assert calc.calculate_dju(19, 20, 18) == 0.0
    assert calc.calculate_dju(19, None, 5) is None


def test_energy_matches_evolution():
    assert calc.calculate_energy_kwh(1.2, 4.9, 89.5) == 5.26


def test_pellet_estimate():
    assert calc.estimate_pellet_kg(2.0, 1.2) == 2.4


def test_power():
    assert calc.useful_power_kw(0, 12, 89.5) == 0
    assert calc.useful_power_kw(50, 12, 100) == 6.0


def test_intensity():
    assert calc.grams_per_dju_m2(1.2, 10.7, 120) == 0.93
    assert calc.grams_per_dju_m2(1.0, 0, 120) is None


def test_status():
    assert calc.status_label(5, const.BOILER_STATUS_MAP) == "Fin combustion"
    assert calc.status_label(99, const.BOILER_STATUS_MAP) == "Attente"
    assert calc.status_label(42, const.BOILER_STATUS_MAP) == "Attente"
    assert calc.status_label(150, const.BOILER_STATUS_MAP) == "Verrouillage chaudière"
    assert calc.status_label(200, const.BOILER_STATUS_MAP) == "Inconnu (200)"


def test_fifo_price_nicouchot_example():
    # Livraison 1 : 1000 kg à 300 € → 0,30 €/kg pour cumul ∈ [0, 1000]
    # Livraison 2 : 800 kg à 256 € → 0,32 €/kg pour cumul ∈ (1000, 1800]
    d1 = calc.PelletDelivery(id=1, day="2024-01-01", quantity_kg=1000, price_eur=300)
    d2 = calc.PelletDelivery(id=2, day="2024-06-01", quantity_kg=800, price_eur=256)
    lots = [d1, d2]
    assert calc.fifo_price_eur_per_kg(500, lots) == 0.3
    assert calc.fifo_price_eur_per_kg(1000, lots) == 0.3
    assert calc.fifo_price_eur_per_kg(1001, lots) == 0.32
    assert calc.fifo_price_eur_per_kg(1800, lots) == 0.32
    assert calc.price_eur_per_kwh(0.3, 4.9, 89.5) == calc.round4(0.3 / (4.9 * 0.895))
    assert calc.cost_eur(10, 0.3) == 3.0


def test_fifo_empty():
    assert calc.fifo_price_eur_per_kg(10, []) is None
    assert calc.cost_eur(5, None) is None

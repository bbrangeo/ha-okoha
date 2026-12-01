"""Unit tests for OkoVision KPI formulas (no Home Assistant install required)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CC = ROOT / "custom_components" / "okovision"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


calc = _load("okovision_calc", CC / "calc.py")
const = _load("okovision_const", CC / "const.py")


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
    assert calc.status_label(99, const.BOILER_STATUS_MAP) == "Inconnu (99)"

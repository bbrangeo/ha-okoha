"""Unit tests for OkoHA diagnostics (FR)."""

from custom_components.okoha.diagnosis import (
    STATUS_FAULT,
    STATUS_INEFFICIENT,
    STATUS_NOTICE,
    STATUS_OK,
    evaluate_diagnosis,
)


def test_ok_when_quiet():
    result = evaluate_diagnosis(
        boiler_code=4,
        boiler_status_text="Combustion",
        error_text=None,
        burner_hours=100.0,
        maintenance_hours_base=50.0,
        maintenance_ts=1_700_000_000.0,
        now_ts=1_700_000_000.0 + 86400,
        day_rows=[
            {"day": "2026-02-20", "starts": 2, "hours": 3.0},
            {"day": "2026-02-21", "starts": 1, "hours": 2.0},
        ],
        today_starts=1.0,
        today_hours=1.5,
        today_iso="2026-02-22",
        flow_deficit_seconds=0.0,
        flow_deficit_k=None,
        sun_days=0,
    )
    assert result.status == STATUS_OK
    assert result.problem is False


def test_short_cycling_inefficient():
    rows = [{"day": f"2026-02-{d:02d}", "starts": 20, "hours": 2.0} for d in range(1, 8)]
    result = evaluate_diagnosis(
        boiler_code=4,
        boiler_status_text="Combustion",
        error_text=None,
        burner_hours=100.0,
        maintenance_hours_base=50.0,
        maintenance_ts=1_700_000_000.0,
        now_ts=1_700_086_400.0,
        day_rows=rows,
        today_starts=18.0,
        today_hours=2.0,
        today_iso="2026-02-08",
        flow_deficit_seconds=0.0,
        flow_deficit_k=None,
        sun_days=0,
    )
    assert result.status == STATUS_INEFFICIENT
    assert any(f["code"] == "short_cycling" for f in result.findings)


def test_fault_and_maintenance():
    result = evaluate_diagnosis(
        boiler_code=11,
        boiler_status_text="Défaut",
        error_text="Ash box full",
        burner_hours=2000.0,
        maintenance_hours_base=100.0,
        maintenance_ts=1_700_000_000.0,
        now_ts=1_700_000_000.0 + 400 * 86400,
        day_rows=[],
        today_starts=0.0,
        today_hours=0.0,
        today_iso="2026-02-22",
        flow_deficit_seconds=0.0,
        flow_deficit_k=None,
        sun_days=0,
    )
    assert result.status == STATUS_FAULT
    assert result.problem is True
    codes = {f["code"] for f in result.findings}
    assert "fault" in codes
    assert "boiler_message" in codes
    assert "maintenance_due" in codes


def test_outside_sensor_notice():
    result = evaluate_diagnosis(
        boiler_code=6,
        boiler_status_text="Arrêt",
        error_text=None,
        burner_hours=10.0,
        maintenance_hours_base=10.0,
        maintenance_ts=1_700_000_000.0,
        now_ts=1_700_086_400.0,
        day_rows=[],
        today_starts=0.0,
        today_hours=0.0,
        today_iso="2026-02-22",
        flow_deficit_seconds=0.0,
        flow_deficit_k=None,
        sun_days=3,
    )
    assert result.status == STATUS_NOTICE
    assert result.summary.startswith("Sonde extérieure")

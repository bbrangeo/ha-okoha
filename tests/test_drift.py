"""Unit tests for OkoHA River drift engine."""

from custom_components.okoha.drift import DriftEngine, compute_drift_index


def test_compute_drift_index_bounds():
    assert compute_drift_index(
        starts_per_day=3,
        runtime_per_start_min=60,
        hours_since_maintenance=0,
        flow_deficit_k=None,
    ) == 0.0
    high = compute_drift_index(
        starts_per_day=20,
        runtime_per_start_min=15,
        hours_since_maintenance=1800,
        flow_deficit_k=10,
    )
    assert high >= 90


def test_engine_learns_and_forecasts():
    eng = DriftEngine()
    assert eng._river_ok is True
    for i in range(12):
        day = f"2026-01-{i + 1:02d}"
        starts = 3 + i * 0.8
        runtime = max(20.0, 70 - i * 3)
        result = eng.observe(
            day=day,
            starts_per_day=starts,
            runtime_per_start_min=runtime,
            hours_since_maintenance=100 + i * 20,
            flow_deficit_k=None,
        )
    assert result.samples == 12
    assert result.index is not None
    assert result.forecast_7d is not None
    assert len(result.history) == 12
    assert len(result.forecast) == 14
    # Rising stress → forecast should not collapse to zero
    assert result.forecast_7d >= 0


def test_engine_persist_roundtrip():
    eng = DriftEngine()
    for i in range(8):
        eng.observe(
            day=f"2026-02-{i + 1:02d}",
            starts_per_day=4,
            runtime_per_start_min=55,
            hours_since_maintenance=200,
            flow_deficit_k=0,
        )
    blob = eng.dump_state()
    assert "series" in blob
    assert blob.get("models_b64")
    eng2 = DriftEngine()
    eng2.load_state(blob)
    assert len(eng2.series) == 8
    r = eng2.observe(
        day="2026-02-09",
        starts_per_day=5,
        runtime_per_start_min=50,
        hours_since_maintenance=220,
        flow_deficit_k=0,
    )
    assert r.samples == 9

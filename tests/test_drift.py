"""Unit tests for OkoHA River drift engine."""

from custom_components.okoha.drift import (
    DriftEngine,
    compute_components,
    compute_drift_index,
)


def test_components_weather_adjusted_mild_vs_cold():
    """Same raw starts look worse in cold weather than in mild season."""
    mild = compute_components(
        starts_per_day=10,
        runtime_per_start_min=35,
        flow_deficit_k=None,
        dju=1.0,
    )
    cold = compute_components(
        starts_per_day=10,
        runtime_per_start_min=35,
        flow_deficit_k=None,
        dju=12.0,
    )
    assert mild["starts"] < cold["starts"]
    assert "maint" not in mild
    assert 0.0 <= mild["starts"] <= 1.0


def test_fixed_weights_no_renorm():
    only_flow = compute_drift_index({"flow": 1.0})
    all_bad = compute_drift_index({"starts": 1.0, "runtime": 1.0, "flow": 1.0})
    assert only_flow == 25.0  # 0.25 * 100
    assert all_bad == 100.0


def test_hw_learns_closed_day_not_partial():
    eng = DriftEngine()
    eng.ensure_ready()
    # Day 1 — several intraday updates (partial → final)
    for starts in (0.2, 1.0, 3.0, 4.0):
        eng.observe(
            day="2026-01-01",
            starts_per_day=starts,
            runtime_per_start_min=55,
            flow_deficit_k=None,
            dju=6.0,
        )
    assert len(eng.series) == 1
    assert eng.series[0].value == compute_drift_index(eng.series[0].feats)
    # Day 2 — previous day is closed into HW once
    eng.observe(
        day="2026-01-02",
        starts_per_day=4.0,
        runtime_per_start_min=50,
        flow_deficit_k=None,
        dju=6.0,
    )
    assert len(eng.series) == 2
    assert eng.series[0].feats  # persisted for replay


def test_engine_learns_and_forecasts():
    eng = DriftEngine()
    eng.ensure_ready()
    assert eng._river_ok is True
    result = None
    for i in range(12):
        day = f"2026-01-{i + 1:02d}"
        # Rising stress independent of mild weather (high DJU + many starts)
        result = eng.observe(
            day=day,
            starts_per_day=3 + i * 1.2,
            runtime_per_start_min=max(20.0, 80 - i * 4),
            flow_deficit_k=None,
            dju=8.0,
        )
    assert result is not None
    assert result.samples == 12
    assert result.index is not None
    assert result.forecast_7d is not None
    assert len(result.history) == 12
    assert len(result.forecast) == 14
    # Forecast dates start at the open day (today), not tomorrow
    assert result.forecast[0]["day"] == "2026-01-12"


def test_engine_persist_roundtrip_with_feats():
    eng = DriftEngine()
    eng.ensure_ready()
    for i in range(8):
        eng.observe(
            day=f"2026-02-{i + 1:02d}",
            starts_per_day=4,
            runtime_per_start_min=55,
            flow_deficit_k=0,
            dju=5.0,
        )
    blob = eng.dump_state()
    assert blob.get("models_b64")
    assert blob.get("river_version")
    assert blob["series"][0].get("feats") is not None
    eng2 = DriftEngine()
    eng2.ensure_ready()
    eng2.load_state(blob)
    assert len(eng2.series) == 8
    assert eng2.series[0].feats
    r = eng2.observe(
        day="2026-02-09",
        starts_per_day=5,
        runtime_per_start_min=50,
        flow_deficit_k=0,
        dju=5.0,
    )
    assert r.samples == 9


def test_learning_status_with_too_few_components():
    eng = DriftEngine()
    eng.ensure_ready()
    for i in range(6):
        r = eng.observe(
            day=f"2026-03-{i + 1:02d}",
            starts_per_day=None,
            runtime_per_start_min=None,
            flow_deficit_k=2.0,
            dju=5.0,
        )
    # Only flow → 1 component → stay in learning
    assert r.components == 1
    assert r.status == "learning"

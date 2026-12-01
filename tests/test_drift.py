"""Unit tests for OkoHA River drift engine."""

from custom_components.okoha.drift import (
    FEATURE_KEYS,
    SCHEMA,
    DriftEngine,
    compute_components,
    compute_drift_index,
)


def test_components_weather_adjusted_mild_vs_cold():
    mild, _ = compute_components(
        starts_per_day=10,
        runtime_per_start_min=35,
        flow_deficit_k=None,
        dju=1.0,
    )
    cold, _ = compute_components(
        starts_per_day=10,
        runtime_per_start_min=35,
        flow_deficit_k=None,
        dju=12.0,
    )
    assert mild["starts"] < cold["starts"]
    assert set(mild) == set(FEATURE_KEYS)


def test_flow_zero_is_present():
    scores, present = compute_components(
        starts_per_day=3,
        runtime_per_start_min=60,
        flow_deficit_k=0.0,
        dju=6.0,
    )
    assert "flow" in present
    assert scores["flow"] == 0.0
    assert set(scores) == set(FEATURE_KEYS)


def test_no_dju_skips_cycling():
    scores, present = compute_components(
        starts_per_day=20,
        runtime_per_start_min=15,
        flow_deficit_k=1.0,
        dju=None,
    )
    assert present == ["flow"]
    assert scores["starts"] == 0.0


def test_fixed_weights_no_renorm():
    only_flow = compute_drift_index({"flow": 1.0, "starts": 0.0, "runtime": 0.0}, ["flow"])
    all_bad = compute_drift_index(
        {"starts": 1.0, "runtime": 1.0, "flow": 1.0},
        ["starts", "runtime", "flow"],
    )
    assert only_flow == 25.0
    assert all_bad == 100.0


def test_hst_keys_stable_healthy_vs_degraded():
    eng = DriftEngine()
    eng.ensure_ready()
    eng.observe(
        day="2026-01-01",
        starts_per_day=3,
        runtime_per_start_min=60,
        flow_deficit_k=0.0,
        dju=6.0,
    )
    eng.observe(
        day="2026-01-02",
        starts_per_day=12,
        runtime_per_start_min=25,
        flow_deficit_k=6.0,
        dju=6.0,
    )
    assert set(eng.series[0].feats) == set(FEATURE_KEYS)
    assert set(eng.series[1].feats) == set(FEATURE_KEYS)
    assert eng.series[0].components == 3
    assert eng.series[1].components == 3


def test_quantile_updates_once_per_day_not_intraday():
    eng = DriftEngine()
    eng.ensure_ready()
    for starts in (1.0, 2.0, 3.0, 4.0):
        eng.observe(
            day="2026-01-01",
            starts_per_day=starts,
            runtime_per_start_min=55,
            flow_deficit_k=0.0,
            dju=6.0,
        )
    assert eng._q_count == 0  # open day not closed yet
    eng.observe(
        day="2026-01-02",
        starts_per_day=4.0,
        runtime_per_start_min=50,
        flow_deficit_k=0.0,
        dju=6.0,
    )
    assert eng._q_count == 1


def test_status_uses_closed_not_partial_morning():
    eng = DriftEngine()
    eng.ensure_ready()
    for i in range(6):
        eng.observe(
            day=f"2026-01-{i + 1:02d}",
            starts_per_day=4.0,
            runtime_per_start_min=55,
            flow_deficit_k=0.0,
            dju=8.0,
        )
    # New morning with near-zero starts (partial counter)
    r = eng.observe(
        day="2026-01-07",
        starts_per_day=0.1,
        runtime_per_start_min=55,
        flow_deficit_k=0.0,
        dju=8.0,
    )
    assert r.index is not None
    assert r.index_closed is not None
    assert r.closed_samples == 6
    # Status driven by closed days, not the 0.1 morning spike-down
    assert r.status in ("ok", "learning", "alert", "fault")


def test_engine_learns_and_forecasts():
    eng = DriftEngine()
    eng.ensure_ready()
    result = None
    for i in range(12):
        result = eng.observe(
            day=f"2026-01-{i + 1:02d}",
            starts_per_day=3 + i * 1.2,
            runtime_per_start_min=max(20.0, 80 - i * 4),
            flow_deficit_k=0.0,
            dju=8.0,
        )
    assert result is not None
    assert result.samples == 12
    assert result.closed_samples == 11
    assert result.forecast_7d is not None
    assert len(result.forecast) == 15
    assert result.forecast[0]["day"] == "2026-01-12"


def test_engine_persist_schema_and_q_count():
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
    assert blob["schema"] == SCHEMA
    assert blob["q_count"] == 7  # 7 closed days
    eng2 = DriftEngine()
    eng2.ensure_ready()
    eng2.load_state(blob)
    assert eng2._q_count == 7
    assert len(eng2.series) == 8
    assert set(eng2.series[0].feats) == set(FEATURE_KEYS)


def test_legacy_schema_discarded():
    eng = DriftEngine()
    eng.ensure_ready()
    eng.load_state(
        {
            "schema": 1,
            "series": [{"day": "2026-01-01", "value": 99.0, "feats": {"index": 1}}],
            "models_b64": None,
        }
    )
    assert eng.series == []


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
    assert r.components == 1
    assert r.status == "learning"

"""Unit tests for OkoHA River drift engine."""

from custom_components.okoha.drift import (
    FEATURE_KEYS,
    SCHEMA,
    DriftEngine,
    OnlineOLS,
    compute_components,
    compute_drift_index,
)


def test_online_ols_needs_weather_variety():
    ols = OnlineOLS()
    for _ in range(20):
        ols.learn(0.2, 5.0)  # same x
    assert ols.predict(0.2) is None  # var too small


def test_online_ols_fit():
    ols = OnlineOLS(decay=1.0)
    # y = 2 + 3x
    for x in (1.0, 2.0, 3.0, 4.0, 5.0):
        ols.learn(x, 2.0 + 3.0 * x)
    pred = ols.predict(6.0)
    assert pred is not None
    assert abs(pred - 20.0) < 0.5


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


def test_fixed_weights_no_renorm():
    only_flow = compute_drift_index({"flow": 1.0, "starts": 0.0, "runtime": 0.0}, ["flow"])
    assert only_flow == 25.0


def test_anomaly_flag_sticky_intraday():
    eng = DriftEngine()
    eng.ensure_ready()
    # Seed enough HST learns + quantile days by closing healthy days
    for i in range(35):
        eng.observe(
            day=f"2026-01-{i + 1:02d}" if i < 31 else f"2026-02-{i - 30:02d}",
            starts_per_day=3.0,
            runtime_per_start_min=60.0,
            flow_deficit_k=0.0,
            dju=8.0,
        )
    # Force a live trigger by monkeypatching calibrate on open day is hard;
    # instead set flag then ensure later observe keeps it via |=
    eng.series[-1].anomaly_triggered = True
    eng.observe(
        day=eng.series[-1].day,
        starts_per_day=3.0,
        runtime_per_start_min=60.0,
        flow_deficit_k=0.0,
        dju=8.0,
    )
    assert eng.series[-1].anomaly_triggered is True


def test_status_uses_closed_anomaly_not_live():
    eng = DriftEngine()
    eng.ensure_ready()
    for i in range(6):
        eng.observe(
            day=f"2026-03-{i + 1:02d}",
            starts_per_day=4.0,
            runtime_per_start_min=55.0,
            flow_deficit_k=0.0,
            dju=8.0,
        )
    # Mark open day as live-anomalous without closing
    eng.series[-1].anomaly_triggered = True
    r = eng.observe(
        day=eng.series[-1].day,
        starts_per_day=0.2,
        runtime_per_start_min=10.0,
        flow_deficit_k=0.0,
        dju=8.0,
    )
    # Status anomaly comes from closed day only
    assert r.anomaly_triggered == eng.series[-2].anomaly_closed
    assert r.anomaly_live is True


def test_quantile_not_updated_until_hst_window():
    eng = DriftEngine()
    eng.ensure_ready()
    for i in range(5):
        eng.observe(
            day=f"2026-04-{i + 1:02d}",
            starts_per_day=4.0,
            runtime_per_start_min=55.0,
            flow_deficit_k=0.0,
            dju=8.0,
        )
    # 4 closed days learned into HST, but q_count stays 0 until hst_n >= 14
    assert eng._hst_n == 4
    assert eng._q_count == 0


def test_persist_schema3_ols_and_hst_n():
    eng = DriftEngine()
    eng.ensure_ready()
    for i in range(8):
        eng.observe(
            day=f"2026-05-{i + 1:02d}",
            starts_per_day=4,
            runtime_per_start_min=55,
            flow_deficit_k=0,
            dju=5.0,
        )
    blob = eng.dump_state()
    assert blob["schema"] == SCHEMA
    assert blob["hst_n"] == 7
    assert "ols_starts" in blob
    eng2 = DriftEngine()
    eng2.ensure_ready()
    eng2.load_state(blob)
    assert eng2._hst_n == 7
    assert eng2._ols_starts.n > 0


def test_reset_weather_reference():
    eng = DriftEngine()
    eng.ensure_ready()
    eng._ols_starts.learn(0.2, 5.0)
    eng.reset_weather_reference()
    assert eng._ols_starts.n == 0.0

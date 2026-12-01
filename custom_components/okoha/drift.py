"""Online drift detection & forecast with River (FR).

Weather-adjusted composite index, HalfSpaceTrees on a fixed [0,1] feature
vector (learn once/day on closed healthy days), Holt forecast from closed
days only. Schema versioned persistence.
"""

from __future__ import annotations

import base64
import logging
import math
import pickle
import threading
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

_LOGGER = logging.getLogger(__name__)

SCHEMA = 3
DRIFT_ALERT = 50.0
DRIFT_FAULT = 70.0
WEATHER_LEARN_MAX = 30.0  # only learn weather priors on clearly healthy days
HISTORY_KEEP = 90
FORECAST_HORIZON = 15  # indices 0..14 (0 = today)
MIN_FORECAST_POINTS = 5
HST_WINDOW = 14
HST_HEIGHT = 3
MIN_ANOMALY_POINTS = HST_WINDOW
MIN_QUANTILE_DAYS = 30
MIN_COMPONENTS = 2
MIN_WEATHER_SAMPLES = 14

FEATURE_KEYS = ("starts", "runtime", "flow")
WEIGHTS = {
    "starts": 0.40,
    "runtime": 0.35,
    "flow": 0.25,
}

STARTS_EXCESS_SPAN = 12.0
RUNTIME_BAD = 20.0
FLOW_K_BAD = 8.0


def _prior_expected_starts(dju: float) -> float:
    return _clamp(2.0 + 8.0 / max(dju, 0.5), 2.0, 14.0)


def _prior_expected_runtime(dju: float) -> float:
    return _clamp(25.0 + 5.0 * max(dju, 0.5), 25.0, 120.0)


@dataclass
class OnlineOLS:
    """Exact online OLS with exponential decay (no River / pickle needed)."""

    decay: float = 0.995  # ~200-day memory
    n: float = 0.0
    sx: float = 0.0
    sy: float = 0.0
    sxx: float = 0.0
    sxy: float = 0.0

    def learn(self, x: float, y: float) -> None:
        d = self.decay
        self.n = d * self.n + 1.0
        self.sx = d * self.sx + x
        self.sy = d * self.sy + y
        self.sxx = d * self.sxx + x * x
        self.sxy = d * self.sxy + x * y

    def predict(self, x: float) -> float | None:
        if self.n < 2:
            return None
        mx, my = self.sx / self.n, self.sy / self.n
        var = self.sxx / self.n - mx * mx
        if var < 1e-6:
            return None
        b = (self.sxy / self.n - mx * my) / var
        return my + b * (x - mx)

    def as_dict(self) -> dict[str, float]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> OnlineOLS:
        if not raw:
            return cls()
        return cls(
            decay=float(raw.get("decay", 0.995)),
            n=float(raw.get("n") or 0.0),
            sx=float(raw.get("sx") or 0.0),
            sy=float(raw.get("sy") or 0.0),
            sxx=float(raw.get("sxx") or 0.0),
            sxy=float(raw.get("sxy") or 0.0),
        )


@dataclass
class DriftPoint:
    day: str
    value: float
    feats: dict[str, float] = field(default_factory=dict)
    present: list[str] = field(default_factory=list)
    components: int = 0
    dju: float | None = None
    raw_starts: float | None = None
    raw_runtime: float | None = None
    anomaly_triggered: bool = False  # sticky live flag (open day)
    anomaly_closed: bool = False  # set once at day close

    def as_dict(self) -> dict[str, Any]:
        return {
            "day": self.day,
            "value": self.value,
            "feats": dict(self.feats),
            "present": list(self.present),
            "components": self.components,
            "dju": self.dju,
            "raw_starts": self.raw_starts,
            "raw_runtime": self.raw_runtime,
            "anomaly_triggered": self.anomaly_triggered,
            "anomaly_closed": self.anomaly_closed,
        }


@dataclass
class DriftResult:
    index: float | None = None
    index_closed: float | None = None
    anomaly_score: float | None = None  # live / indicative
    anomaly_triggered: bool = False  # from last closed day
    anomaly_live: bool = False
    forecast_7d: float | None = None
    forecast_14d: float | None = None
    days_to_threshold: int | None = None
    status: str = "learning"
    status_label: str = "Apprentissage"
    summary: str = "Collecte des données pour apprendre le comportement normal."
    history: list[dict[str, Any]] = field(default_factory=list)
    forecast: list[dict[str, Any]] = field(default_factory=list)
    problem: bool = False
    samples: int = 0
    closed_samples: int = 0
    components: int = 0
    components_detail: dict[str, float] = field(default_factory=dict)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _hst_vector(partial: dict[str, float]) -> dict[str, float]:
    return {k: float(partial.get(k, 0.0)) for k in FEATURE_KEYS}


def compute_components(
    *,
    starts_per_day: float | None,
    runtime_per_start_min: float | None,
    flow_deficit_k: float | None,
    dju: float | None,
    expected_starts: float | None = None,
    expected_runtime: float | None = None,
) -> tuple[dict[str, float], list[str]]:
    scores = dict.fromkeys(FEATURE_KEYS, 0.0)
    present: list[str] = []

    if starts_per_day is not None and dju is not None:
        exp = (
            expected_starts
            if expected_starts is not None
            else _prior_expected_starts(float(dju))
        )
        excess = float(starts_per_day) - float(exp)
        scores["starts"] = _clamp(excess / STARTS_EXCESS_SPAN, 0.0, 1.0)
        present.append("starts")

    if (
        runtime_per_start_min is not None
        and runtime_per_start_min > 0
        and dju is not None
    ):
        exp_rt = (
            expected_runtime
            if expected_runtime is not None
            else _prior_expected_runtime(float(dju))
        )
        deficit = float(exp_rt) - float(runtime_per_start_min)
        span = max(float(exp_rt) - RUNTIME_BAD, 1.0)
        scores["runtime"] = _clamp(deficit / span, 0.0, 1.0)
        present.append("runtime")

    if flow_deficit_k is not None:
        scores["flow"] = _clamp(max(float(flow_deficit_k), 0.0) / FLOW_K_BAD, 0.0, 1.0)
        present.append("flow")

    return scores, present


def compute_drift_index(scores: dict[str, float], present: list[str]) -> float:
    if not present:
        return 0.0
    score = sum(scores.get(k, 0.0) * WEIGHTS[k] for k in present if k in WEIGHTS)
    return round(100.0 * score, 1)


def _status_for(
    index: float | None,
    *,
    anomaly_triggered: bool,
    closed_samples: int,
    components: int,
) -> tuple[str, str, str, bool]:
    if (
        closed_samples < MIN_FORECAST_POINTS
        or index is None
        or components < MIN_COMPONENTS
    ):
        return (
            "learning",
            "Apprentissage",
            "Collecte des données pour apprendre le comportement normal.",
            False,
        )
    if index >= DRIFT_FAULT:
        return (
            "fault",
            "Dérive critique",
            f"Indice de dérive à {index:.0f}/100 — risque de défaut, anticiper un entretien.",
            True,
        )
    if index >= DRIFT_ALERT or anomaly_triggered:
        return (
            "alert",
            "Dérive en hausse",
            f"Indice de dérive à {index:.0f}/100 — surveiller cycles, durée de marche et circuit.",
            True,
        )
    return (
        "ok",
        "Stable",
        f"Indice de dérive à {index:.0f}/100 — comportement dans la norme apprise.",
        False,
    )


class DriftEngine:
    """River HST + Holt + OnlineOLS weather priors. Thread-safe."""

    def __init__(self) -> None:
        self.series: list[DriftPoint] = []
        self._hst: Any = None
        self._hw: Any = None
        self._score_quantile: Any = None
        self._ols_starts = OnlineOLS()
        self._ols_runtime = OnlineOLS()
        self._q_count = 0
        self._hst_n = 0
        self._river_ok = False
        self._river_version: str | None = None
        self._ready = False
        self._pending_state: dict[str, Any] | None = None
        self._lock = threading.RLock()

    def ensure_ready(self) -> None:
        with self._lock:
            if self._ready:
                return
            self._ensure_models()
            self._ready = True
            if self._pending_state is not None:
                state = self._pending_state
                self._pending_state = None
                self._load_state_unlocked(state)

    def _ensure_models(self) -> None:
        try:
            import river
            from river.anomaly import HalfSpaceTrees
            from river.stats import Quantile
            from river.time_series import HoltWinters

            self._river_version = getattr(river, "__version__", "unknown")
            if self._hst is None:
                self._hst = HalfSpaceTrees(
                    n_trees=25,
                    height=HST_HEIGHT,
                    window_size=HST_WINDOW,
                    seed=42,
                )
            if self._hw is None:
                self._hw = HoltWinters(alpha=0.4, beta=0.15, gamma=None)
            if self._score_quantile is None:
                self._score_quantile = Quantile(0.99)
            self._river_ok = True
        except ImportError:
            _LOGGER.warning("river not installed — drift forecast disabled")
            self._river_ok = False

    def _expected_starts(self, dju: float) -> float:
        if self._ols_starts.n >= MIN_WEATHER_SAMPLES:
            pred = self._ols_starts.predict(1.0 / max(dju, 0.5))
            if pred is not None and math.isfinite(pred):
                return _clamp(pred, 1.0, 20.0)
        return _prior_expected_starts(dju)

    def _expected_runtime(self, dju: float) -> float:
        if self._ols_runtime.n >= MIN_WEATHER_SAMPLES:
            pred = self._ols_runtime.predict(float(dju))
            if pred is not None and math.isfinite(pred):
                return _clamp(pred, 15.0, 180.0)
        return _prior_expected_runtime(dju)

    def load_state(self, stored: dict[str, Any] | None) -> None:
        with self._lock:
            if not self._ready:
                self._pending_state = stored
                return
            self._load_state_unlocked(stored)

    def _load_state_unlocked(self, stored: dict[str, Any] | None) -> None:
        stored = stored or {}
        series: list[DriftPoint] = []
        if int(stored.get("schema") or 0) == SCHEMA:
            for row in stored.get("series") or []:
                try:
                    feats = _hst_vector(row.get("feats") or {})
                    present = [str(x) for x in (row.get("present") or [])]
                    series.append(
                        DriftPoint(
                            day=str(row["day"]),
                            value=float(row["value"]),
                            feats=feats,
                            present=present,
                            components=int(row.get("components") or len(present)),
                            dju=(
                                float(row["dju"])
                                if row.get("dju") is not None
                                else None
                            ),
                            raw_starts=(
                                float(row["raw_starts"])
                                if row.get("raw_starts") is not None
                                else None
                            ),
                            raw_runtime=(
                                float(row["raw_runtime"])
                                if row.get("raw_runtime") is not None
                                else None
                            ),
                            anomaly_triggered=bool(row.get("anomaly_triggered")),
                            anomaly_closed=bool(row.get("anomaly_closed")),
                        )
                    )
                except (KeyError, TypeError, ValueError):
                    continue
        elif stored.get("series"):
            _LOGGER.info("Drift schema mismatch — discarding legacy series")
        self.series = series[-HISTORY_KEEP:]
        self._q_count = int(stored.get("q_count") or 0)
        self._hst_n = int(stored.get("hst_n") or 0)
        self._ols_starts = OnlineOLS.from_dict(stored.get("ols_starts"))
        self._ols_runtime = OnlineOLS.from_dict(stored.get("ols_runtime"))

        stored_ver = stored.get("river_version")
        blob = stored.get("models_b64")
        rebuild = int(stored.get("schema") or 0) != SCHEMA
        if blob and stored_ver and self._river_version and stored_ver != self._river_version:
            _LOGGER.info(
                "River version changed (%s → %s) — rebuilding drift models",
                stored_ver,
                self._river_version,
            )
            rebuild = True
        if blob and not rebuild:
            try:
                raw = base64.b64decode(blob.encode("ascii"))
                models = pickle.loads(raw)  # noqa: S301 — local HA store only
                self._hst = models.get("hst")
                self._hw = models.get("hw")
                self._score_quantile = models.get("quantile")
                self._river_ok = self._hst is not None and self._hw is not None
                if self._river_ok:
                    self._ensure_models()
            except Exception:  # noqa: BLE001
                _LOGGER.warning("Failed to restore River models — rebuilding", exc_info=True)
                rebuild = True
        if not blob or rebuild:
            self._hst = None
            self._hw = None
            self._score_quantile = None
            self._q_count = 0
            self._hst_n = 0
            if rebuild and int(stored.get("schema") or 0) != SCHEMA:
                self._ols_starts = OnlineOLS()
                self._ols_runtime = OnlineOLS()
            self._ensure_models()
            self._replay_models()

    def dump_state(self) -> dict[str, Any]:
        with self._lock:
            payload: dict[str, Any] = {
                "schema": SCHEMA,
                "series": [p.as_dict() for p in self.series[-HISTORY_KEEP:]],
                "river_version": self._river_version,
                "q_count": self._q_count,
                "hst_n": self._hst_n,
                "ols_starts": self._ols_starts.as_dict(),
                "ols_runtime": self._ols_runtime.as_dict(),
            }
            if self._river_ok and self._hst is not None and self._hw is not None:
                try:
                    blob = pickle.dumps(
                        {
                            "hst": self._hst,
                            "hw": self._hw,
                            "quantile": self._score_quantile,
                        }
                    )
                    payload["models_b64"] = base64.b64encode(blob).decode("ascii")
                except Exception:  # noqa: BLE001
                    _LOGGER.debug("Could not pickle River models", exc_info=True)
            return payload

    def reset_weather_reference(self) -> None:
        """Clear OnlineOLS weather priors (manual recalibration)."""
        with self._lock:
            self._ols_starts = OnlineOLS()
            self._ols_runtime = OnlineOLS()
            _LOGGER.info("Drift weather reference reset")

    def _closed_points(self) -> list[DriftPoint]:
        if len(self.series) <= 1:
            return []
        return self.series[:-1]

    def _replay_models(self) -> None:
        if not self._river_ok:
            return
        self._hst = None
        self._hw = None
        self._score_quantile = None
        self._q_count = 0
        self._hst_n = 0
        # Keep OLS from store when schema matches; replay only River models
        ols_s, ols_r = self._ols_starts, self._ols_runtime
        self._ensure_models()
        self._ols_starts, self._ols_runtime = ols_s, ols_r
        for point in self._closed_points():
            self._close_day_into_models(point)

    def _close_day_into_models(self, point: DriftPoint) -> float | None:
        """Score before learn; calibrate; update quantile; learn if healthy."""
        feats = _hst_vector(point.feats)
        raw_score = self._score_hst_raw(feats)
        triggered = False
        if raw_score is not None and self._hst_n >= HST_WINDOW:
            _, triggered = self._calibrate_anomaly(raw_score)
            if self._score_quantile is not None:
                try:
                    self._score_quantile.update(raw_score)
                    self._q_count += 1
                except Exception:  # noqa: BLE001
                    pass
        point.anomaly_closed = triggered
        point.anomaly_triggered = point.anomaly_triggered or triggered

        healthy = (
            point.value < DRIFT_ALERT
            and not triggered
            and not point.anomaly_closed
        )
        if healthy:
            self._learn_hst(feats)
        if point.value < WEATHER_LEARN_MAX and not triggered:
            self._learn_weather(point)
        self._learn_hw(point.value)
        return raw_score

    def _learn_weather(self, point: DriftPoint) -> None:
        if point.dju is None:
            return
        dju = max(float(point.dju), 0.5)
        if point.raw_starts is not None:
            self._ols_starts.learn(1.0 / dju, float(point.raw_starts))
        if point.raw_runtime is not None:
            self._ols_runtime.learn(dju, float(point.raw_runtime))

    def _score_hst_raw(self, features: dict[str, float]) -> float | None:
        if not self._river_ok or self._hst is None:
            return None
        try:
            return float(self._hst.score_one(_hst_vector(features)))
        except Exception:  # noqa: BLE001
            _LOGGER.debug("River HST score failed", exc_info=True)
            return None

    def _score_hst(self, features: dict[str, float]) -> float | None:
        if self._hst_n < MIN_ANOMALY_POINTS:
            return None
        return self._score_hst_raw(features)

    def _learn_hst(self, features: dict[str, float]) -> None:
        if not self._river_ok or self._hst is None:
            return
        try:
            self._hst.learn_one(_hst_vector(features))
            self._hst_n += 1
        except Exception:  # noqa: BLE001
            _LOGGER.debug("River HST learn failed", exc_info=True)

    def _learn_hw(self, value: float) -> None:
        if not self._river_ok or self._hw is None:
            return
        try:
            self._hw.learn_one(float(value))
        except Exception:  # noqa: BLE001
            _LOGGER.debug("River Holt learn failed", exc_info=True)

    def _calibrate_anomaly(self, raw: float | None) -> tuple[float | None, bool]:
        if raw is None:
            return None, False
        if self._q_count < MIN_QUANTILE_DAYS or self._score_quantile is None:
            return round(raw, 3), False
        try:
            q = float(self._score_quantile.get())
            triggered = q > 0 and raw >= q
        except Exception:  # noqa: BLE001
            triggered = False
        return round(raw, 3), triggered

    def observe(
        self,
        *,
        day: str,
        starts_per_day: float | None,
        runtime_per_start_min: float | None,
        flow_deficit_k: float | None,
        dju: float | None = None,
    ) -> DriftResult:
        with self._lock:
            if not self._ready:
                _LOGGER.warning(
                    "DriftEngine.observe() called before ensure_ready — "
                    "blocking River import on this thread"
                )
                self._ensure_models()
                self._ready = True

            exp_starts = self._expected_starts(float(dju)) if dju is not None else None
            exp_runtime = (
                self._expected_runtime(float(dju)) if dju is not None else None
            )
            comps, present = compute_components(
                starts_per_day=starts_per_day,
                runtime_per_start_min=runtime_per_start_min,
                flow_deficit_k=flow_deficit_k,
                dju=dju,
                expected_starts=exp_starts,
                expected_runtime=exp_runtime,
            )
            feats = _hst_vector(comps)
            index = compute_drift_index(comps, present)

            point = DriftPoint(
                day=day,
                value=index,
                feats=feats,
                present=list(present),
                components=len(present),
                dju=dju,
                raw_starts=starts_per_day,
                raw_runtime=runtime_per_start_min,
            )

            if self.series and self.series[-1].day == day:
                point.anomaly_triggered = self.series[-1].anomaly_triggered
                point.anomaly_closed = self.series[-1].anomaly_closed
                self.series[-1] = point
            else:
                if self.series:
                    self._close_day_into_models(self.series[-1])
                self.series.append(point)
                self.series = self.series[-HISTORY_KEEP:]

            anomaly_raw = self._score_hst(feats)
            anomaly, live_triggered = self._calibrate_anomaly(anomaly_raw)
            if self.series:
                self.series[-1].anomaly_triggered |= live_triggered

            return self._result(anomaly, live_triggered, comps, present)

    def _linear_fit(self) -> tuple[float, float, int]:
        vals = [p.value for p in self._closed_points()[-14:]]
        n = len(vals)
        if n < 2:
            base = vals[-1] if vals else 0.0
            return 0.0, base, n
        xs = list(range(n))
        mean_x = sum(xs) / n
        mean_y = sum(vals) / n
        var_x = sum((x - mean_x) ** 2 for x in xs) or 1.0
        slope = (
            sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, vals, strict=True))
            / var_x
        )
        intercept = mean_y - slope * mean_x
        return slope, intercept, n

    def _forecast(self, horizon: int) -> list[float]:
        closed = len(self._closed_points())
        if self._river_ok and self._hw is not None and closed >= MIN_FORECAST_POINTS:
            try:
                preds = [float(v) for v in self._hw.forecast(horizon)]
                return [round(_clamp(v, 0.0, 100.0), 1) for v in preds]
            except Exception:  # noqa: BLE001
                pass
        return self._linear_forecast(horizon)

    def _linear_forecast(self, horizon: int) -> list[float]:
        slope, intercept, n = self._linear_fit()
        if n < 2:
            return [round(intercept, 1)] * horizon
        out = []
        for h in range(1, horizon + 1):
            out.append(round(_clamp(intercept + slope * (n - 1 + h), 0.0, 100.0), 1))
        return out

    def _days_to_threshold(self, forecast: list[float], closed_index: float) -> int | None:
        if closed_index >= DRIFT_ALERT:
            return 0
        for i, v in enumerate(forecast):
            if v >= DRIFT_ALERT:
                return i
        # Extrapolate from today's estimate (forecast[0]), not yesterday's index
        today_est = forecast[0] if forecast else closed_index
        if today_est >= DRIFT_ALERT:
            return 0
        slope, _intercept, n = self._linear_fit()
        if n >= 3 and slope > 0.05:
            days = math.ceil((DRIFT_ALERT - today_est) / slope)
            return days if 0 < days <= 90 else None
        return None

    def _forecast_at(self, forecast_vals: list[float], days: int) -> float | None:
        if days < len(forecast_vals):
            return forecast_vals[days]
        return forecast_vals[-1] if forecast_vals else None

    def _result(
        self,
        anomaly: float | None,
        anomaly_live: bool,
        comps: dict[str, float],
        present: list[str],
    ) -> DriftResult:
        open_index = self.series[-1].value if self.series else None
        closed = self._closed_points()
        closed_index = closed[-1].value if closed else None
        closed_n = len(closed)
        anomaly_closed = closed[-1].anomaly_closed if closed else False
        status_components = closed[-1].components if closed else len(present)

        forecast_vals = self._forecast(FORECAST_HORIZON) if closed_n else []
        f7 = self._forecast_at(forecast_vals, 7)
        f14 = self._forecast_at(forecast_vals, 14)
        days = (
            self._days_to_threshold(forecast_vals, closed_index)
            if closed_index is not None
            else None
        )
        status, label, summary, problem = _status_for(
            closed_index,
            anomaly_triggered=anomaly_closed,
            closed_samples=closed_n,
            components=status_components,
        )
        if (
            days is not None
            and status == "ok"
            and days <= 14
            and status_components >= MIN_COMPONENTS
            and closed_index is not None
        ):
            summary = (
                f"Indice clôturé {closed_index:.0f}/100 — seuil d'alerte estimé dans ~{days} j "
                f"(prévision 7 j : {f7 if f7 is not None else '—'})."
            )
            if days <= 7:
                status, label, problem = "alert", "Dérive anticipée", True

        forecast_points: list[dict[str, Any]] = []
        if self.series and forecast_vals:
            try:
                start = date.fromisoformat(self.series[-1].day)
            except ValueError:
                start = None
            if start is not None:
                for i, val in enumerate(forecast_vals):
                    forecast_points.append(
                        {"day": (start + timedelta(days=i)).isoformat(), "value": val}
                    )

        return DriftResult(
            index=open_index,
            index_closed=closed_index,
            anomaly_score=anomaly,
            anomaly_triggered=anomaly_closed,
            anomaly_live=anomaly_live or bool(
                self.series[-1].anomaly_triggered if self.series else False
            ),
            forecast_7d=f7,
            forecast_14d=f14,
            days_to_threshold=days,
            status=status,
            status_label=label,
            summary=summary,
            history=[p.as_dict() for p in self.series[-60:]],
            forecast=forecast_points,
            problem=problem,
            samples=len(self.series),
            closed_samples=closed_n,
            components=len(present),
            components_detail={k: comps[k] for k in present},
        )

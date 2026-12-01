"""Online drift detection & forecast with River (FR).

Composite health/drift index (0–100) from weather-adjusted Modbus KPIs,
HalfSpaceTrees anomaly on [0,1] components (learn once/day, freeze when alert),
Holt (no weekly seasonality) forecast from closed days only.
"""

from __future__ import annotations

import base64
import logging
import math
import pickle
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

_LOGGER = logging.getLogger(__name__)

DRIFT_ALERT = 50.0
DRIFT_FAULT = 70.0
HISTORY_KEEP = 90
FORECAST_HORIZON = 14
MIN_FORECAST_POINTS = 5
MIN_ANOMALY_POINTS = 10
MIN_COMPONENTS = 2

# Fixed weights — missing components contribute 0 (no renormalisation)
WEIGHTS = {
    "starts": 0.40,
    "runtime": 0.35,
    "flow": 0.25,
}

STARTS_REF = 3.0
STARTS_BAD = 15.0
RUNTIME_REF = 60.0
RUNTIME_BAD = 20.0
FLOW_K_BAD = 8.0


@dataclass
class DriftPoint:
    day: str
    value: float
    feats: dict[str, float] = field(default_factory=dict)
    components: int = 0
    dju: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "day": self.day,
            "value": self.value,
            "feats": dict(self.feats),
            "components": self.components,
            "dju": self.dju,
        }


@dataclass
class DriftResult:
    index: float | None = None
    anomaly_score: float | None = None
    anomaly_triggered: bool = False
    forecast_7d: float | None = None
    forecast_14d: float | None = None
    days_to_threshold: int | None = None
    status: str = "learning"  # learning | ok | alert | fault
    status_label: str = "Apprentissage"
    summary: str = "Collecte des données pour apprendre le comportement normal."
    history: list[dict[str, Any]] = field(default_factory=list)
    forecast: list[dict[str, Any]] = field(default_factory=list)
    problem: bool = False
    samples: int = 0
    components: int = 0
    components_detail: dict[str, float] = field(default_factory=dict)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def compute_components(
    *,
    starts_per_day: float | None,
    runtime_per_start_min: float | None,
    flow_deficit_k: float | None,
    dju: float | None,
) -> dict[str, float]:
    """Return [0,1] sub-scores. Keys absent when input unavailable.

    Cycling scores are weather-adjusted via DJU so mild-season short cycles
    do not look like a fault.
    """
    out: dict[str, float] = {}
    dju_eff = max(float(dju) if dju is not None else 5.0, 0.5)

    if starts_per_day is not None:
        # Mild weather → more starts expected; cold → fewer
        expected = _clamp(2.0 + 8.0 / dju_eff, 2.0, 14.0)
        excess = float(starts_per_day) - expected
        out["starts"] = _clamp(excess / (STARTS_BAD - STARTS_REF), 0.0, 1.0)

    if runtime_per_start_min is not None and runtime_per_start_min > 0:
        expected_rt = _clamp(25.0 + 5.0 * dju_eff, 25.0, 120.0)
        deficit = expected_rt - float(runtime_per_start_min)
        span = max(expected_rt - RUNTIME_BAD, 1.0)
        out["runtime"] = _clamp(deficit / span, 0.0, 1.0)

    if flow_deficit_k is not None and flow_deficit_k > 0:
        out["flow"] = _clamp(float(flow_deficit_k) / FLOW_K_BAD, 0.0, 1.0)

    return out


def compute_drift_index(components: dict[str, float]) -> float:
    """Fixed-weight sum (missing keys = 0). Comparable day to day."""
    if not components:
        return 0.0
    score = sum(components.get(k, 0.0) * w for k, w in WEIGHTS.items())
    return round(100.0 * score, 1)


def _status_for(
    index: float | None,
    *,
    anomaly_triggered: bool,
    samples: int,
    components: int,
) -> tuple[str, str, str, bool]:
    if samples < MIN_FORECAST_POINTS or index is None or components < MIN_COMPONENTS:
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
    """River HalfSpaceTrees + Holt around a weather-adjusted drift index.

    Construction does not import River. Call ``ensure_ready()`` from an
    executor before load/observe/dump.
    """

    def __init__(self) -> None:
        self.series: list[DriftPoint] = []
        self._hst: Any = None
        self._hw: Any = None
        self._score_quantile: Any = None
        self._river_ok = False
        self._river_version: str | None = None
        self._ready = False
        self._pending_state: dict[str, Any] | None = None

    def ensure_ready(self) -> None:
        """Import River and build models (blocking — run in executor)."""
        if self._ready:
            return
        self._ensure_models()
        self._ready = True
        if self._pending_state is not None:
            state = self._pending_state
            self._pending_state = None
            self.load_state(state)

    def _ensure_models(self) -> None:
        try:
            import river
            from river.anomaly import HalfSpaceTrees
            from river.stats import Quantile
            from river.time_series import HoltWinters

            self._river_version = getattr(river, "__version__", "unknown")
            if self._hst is None:
                # features already in [0,1]
                self._hst = HalfSpaceTrees(
                    n_trees=25, height=6, window_size=40, seed=42
                )
            if self._hw is None:
                # No weekly seasonality — boiler load follows weather, not weekday
                self._hw = HoltWinters(alpha=0.4, beta=0.15, gamma=None)
            if self._score_quantile is None:
                self._score_quantile = Quantile(0.99)
            self._river_ok = True
        except ImportError:
            _LOGGER.warning("river not installed — drift forecast disabled")
            self._river_ok = False

    def load_state(self, stored: dict[str, Any] | None) -> None:
        if not self._ready:
            self._pending_state = stored
            return
        stored = stored or {}
        series: list[DriftPoint] = []
        for row in stored.get("series") or []:
            try:
                feats = row.get("feats") or {}
                series.append(
                    DriftPoint(
                        day=str(row["day"]),
                        value=float(row["value"]),
                        feats={str(k): float(v) for k, v in feats.items()},
                        components=int(row.get("components") or len(feats)),
                        dju=(
                            float(row["dju"])
                            if row.get("dju") is not None
                            else None
                        ),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
        self.series = series[-HISTORY_KEEP:]

        stored_ver = stored.get("river_version")
        blob = stored.get("models_b64")
        rebuild = False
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
                if self._score_quantile is None and self._river_ok:
                    from river.stats import Quantile

                    self._score_quantile = Quantile(0.99)
            except Exception:  # noqa: BLE001
                _LOGGER.warning("Failed to restore River models — rebuilding", exc_info=True)
                rebuild = True
        if not blob or rebuild:
            self._hst = None
            self._hw = None
            self._score_quantile = None
            self._ensure_models()
            self._replay_models()

    def dump_state(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "series": [p.as_dict() for p in self.series[-HISTORY_KEEP:]],
            "river_version": self._river_version,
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

    def _replay_models(self) -> None:
        if not self._river_ok or not self.series:
            return
        self._hst = None
        self._hw = None
        self._score_quantile = None
        self._ensure_models()
        for point in self.series:
            feats = point.feats or {"starts": 0.0}
            # Replay closed days only — learn both models
            if point.value < DRIFT_ALERT:
                self._learn_hst(feats)
            self._learn_hw(point.value)
            # Rebuild quantile from replayed scores lightly
            if self._hst is not None and self._score_quantile is not None:
                try:
                    s = float(self._hst.score_one(feats))
                    self._score_quantile.update(s)
                except Exception:  # noqa: BLE001
                    pass

    def _score_hst(self, features: dict[str, float]) -> float | None:
        if not self._river_ok or self._hst is None or not features:
            return None
        if len(self.series) < MIN_ANOMALY_POINTS:
            return None
        try:
            return float(self._hst.score_one(features))
        except Exception:  # noqa: BLE001
            _LOGGER.debug("River HST score failed", exc_info=True)
            return None

    def _learn_hst(self, features: dict[str, float]) -> None:
        if not self._river_ok or self._hst is None or not features:
            return
        try:
            self._hst.learn_one(features)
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
        triggered = False
        if self._score_quantile is not None:
            try:
                # Need a few updates before trusting the quantile
                q = float(self._score_quantile.get())
                if len(self.series) >= MIN_ANOMALY_POINTS and q > 0:
                    triggered = raw >= q and raw > 0
                self._score_quantile.update(raw)
            except Exception:  # noqa: BLE001
                triggered = raw >= 0.85
        else:
            triggered = raw >= 0.85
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
        if not self._ready:
            self.ensure_ready()

        comps = compute_components(
            starts_per_day=starts_per_day,
            runtime_per_start_min=runtime_per_start_min,
            flow_deficit_k=flow_deficit_k,
            dju=dju,
        )
        index = compute_drift_index(comps)
        n_comp = len(comps)

        if self.series and self.series[-1].day == day:
            # Intraday: update open day, score only — never learn
            self.series[-1] = DriftPoint(
                day=day,
                value=index,
                feats=dict(comps),
                components=n_comp,
                dju=dju,
            )
            anomaly_raw = self._score_hst(comps)
        else:
            # Day change: close previous day into models, then open today
            if self.series:
                prev = self.series[-1]
                # Do not absorb ongoing drift into the reference model
                if prev.value < DRIFT_ALERT and prev.feats:
                    self._learn_hst(prev.feats)
                self._learn_hw(prev.value)
            anomaly_raw = self._score_hst(comps)
            self.series.append(
                DriftPoint(
                    day=day,
                    value=index,
                    feats=dict(comps),
                    components=n_comp,
                    dju=dju,
                )
            )
            self.series = self.series[-HISTORY_KEEP:]

        anomaly, triggered = self._calibrate_anomaly(anomaly_raw)
        return self._result(anomaly, triggered, comps)

    def _linear_fit(self) -> tuple[float, float, int]:
        """Return slope, intercept, n for recent series values."""
        vals = [p.value for p in self.series[-14:]]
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
        # HW has been trained on closed days only; need enough closed points.
        closed = max(0, len(self.series) - 1)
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
            base = intercept
            return [round(base, 1)] * horizon
        out = []
        for h in range(1, horizon + 1):
            # Next steps after last closed-ish point (n-1)
            out.append(round(_clamp(intercept + slope * (n - 1 + h), 0.0, 100.0), 1))
        return out

    def _days_to_threshold(self, forecast: list[float], index: float) -> int | None:
        if index >= DRIFT_ALERT:
            return 0
        for i, v in enumerate(forecast, start=1):
            if v >= DRIFT_ALERT:
                return i
        slope, _intercept, n = self._linear_fit()
        if n >= 3 and slope > 0.05:
            days = math.ceil((DRIFT_ALERT - index) / slope)
            return days if 0 < days <= 90 else None
        return None

    def _forecast_at(self, forecast_vals: list[float], days: int) -> float | None:
        idx = days - 1
        if 0 <= idx < len(forecast_vals):
            return forecast_vals[idx]
        return None

    def _result(
        self,
        anomaly: float | None,
        anomaly_triggered: bool,
        comps: dict[str, float],
    ) -> DriftResult:
        index = self.series[-1].value if self.series else None
        n_comp = self.series[-1].components if self.series else 0
        samples = len(self.series)
        forecast_vals = self._forecast(FORECAST_HORIZON) if index is not None else []
        f7 = self._forecast_at(forecast_vals, 7)
        f14 = self._forecast_at(forecast_vals, 14)
        days = (
            self._days_to_threshold(forecast_vals, index or 0.0)
            if index is not None
            else None
        )
        status, label, summary, problem = _status_for(
            index,
            anomaly_triggered=anomaly_triggered,
            samples=samples,
            components=n_comp,
        )
        if days is not None and status == "ok" and days <= 14 and n_comp >= MIN_COMPONENTS:
            summary = (
                f"Indice {index:.0f}/100 — seuil d'alerte estimé dans ~{days} j "
                f"(prévision 7 j : {f7 if f7 is not None else '—'})."
            )
            if days <= 7:
                status, label, problem = "alert", "Dérive anticipée", True

        # HW was fed with yesterday at day-change → forecast[0] = today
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
            index=index,
            anomaly_score=anomaly,
            anomaly_triggered=anomaly_triggered,
            forecast_7d=f7,
            forecast_14d=f14,
            days_to_threshold=days,
            status=status,
            status_label=label,
            summary=summary,
            history=[p.as_dict() for p in self.series[-60:]],
            forecast=forecast_points,
            problem=problem,
            samples=samples,
            components=n_comp,
            components_detail=dict(comps),
        )

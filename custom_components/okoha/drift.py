"""Online drift detection & forecast with River (FR).

Composite health/drift index (0–100) from Modbus KPIs, learned anomaly score
via HalfSpaceTrees, and 7/14-day forecast via HoltWinters.
"""

from __future__ import annotations

import base64
import logging
import math
import pickle
from dataclasses import asdict, dataclass, field
from typing import Any

_LOGGER = logging.getLogger(__name__)

DRIFT_ALERT = 50.0
DRIFT_FAULT = 70.0
HISTORY_KEEP = 90
FORECAST_HORIZON = 14
HW_SEASONALITY = 7
MIN_FORECAST_POINTS = HW_SEASONALITY
MIN_ANOMALY_POINTS = 10

STARTS_REF = 3.0
STARTS_BAD = 15.0
RUNTIME_REF = 60.0
RUNTIME_BAD = 20.0
MAINT_HOURS_REF = 1800.0
FLOW_K_BAD = 8.0


@dataclass
class DriftPoint:
    day: str
    value: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DriftResult:
    index: float | None = None
    anomaly_score: float | None = None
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


def compute_drift_index(
    *,
    starts_per_day: float | None,
    runtime_per_start_min: float | None,
    hours_since_maintenance: float | None,
    flow_deficit_k: float | None,
) -> float:
    """Weighted 0–100 composite (higher = worse)."""
    parts: list[tuple[float, float]] = []

    if starts_per_day is not None:
        s = _clamp((starts_per_day - STARTS_REF) / (STARTS_BAD - STARTS_REF), 0.0, 1.0)
        parts.append((s, 0.35))

    if runtime_per_start_min is not None and runtime_per_start_min > 0:
        r = _clamp(
            (RUNTIME_REF - runtime_per_start_min) / (RUNTIME_REF - RUNTIME_BAD),
            0.0,
            1.0,
        )
        parts.append((r, 0.30))

    if hours_since_maintenance is not None:
        m = _clamp(hours_since_maintenance / MAINT_HOURS_REF, 0.0, 1.2)
        parts.append((min(m, 1.0), 0.20))

    if flow_deficit_k is not None and flow_deficit_k > 0:
        f = _clamp(flow_deficit_k / FLOW_K_BAD, 0.0, 1.0)
        parts.append((f, 0.15))

    if not parts:
        return 0.0
    weight = sum(w for _, w in parts)
    score = sum(v * w for v, w in parts) / weight
    return round(100.0 * score, 1)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _status_for(index: float | None, anomaly: float | None, samples: int) -> tuple[str, str, str, bool]:
    if samples < MIN_FORECAST_POINTS or index is None:
        return (
            "learning",
            "Apprentissage",
            "Collecte des données pour apprendre le comportement normal.",
            False,
        )
    if index >= DRIFT_FAULT or (anomaly is not None and anomaly >= 0.85):
        return (
            "fault",
            "Dérive critique",
            f"Indice de dérive à {index:.0f}/100 — risque de défaut, anticiper un entretien.",
            True,
        )
    if index >= DRIFT_ALERT or (anomaly is not None and anomaly >= 0.6):
        return (
            "alert",
            "Dérive en hausse",
            f"Indice de dérive à {index:.0f}/100 — surveiller cycles, durée de marche et entretien.",
            True,
        )
    return (
        "ok",
        "Stable",
        f"Indice de dérive à {index:.0f}/100 — comportement dans la norme apprise.",
        False,
    )


class DriftEngine:
    """River HalfSpaceTrees + HoltWinters around a composite drift index."""

    def __init__(self) -> None:
        self.series: list[DriftPoint] = []
        self._hst: Any = None
        self._hw: Any = None
        self._river_ok = False
        self._ensure_models()

    def _ensure_models(self) -> None:
        try:
            from river.anomaly import HalfSpaceTrees
            from river.time_series import HoltWinters

            if self._hst is None:
                self._hst = HalfSpaceTrees(
                    n_trees=25, height=6, window_size=40, seed=42
                )
            if self._hw is None:
                self._hw = HoltWinters(
                    alpha=0.4,
                    beta=0.15,
                    gamma=0.1,
                    seasonality=HW_SEASONALITY,
                )
            self._river_ok = True
        except ImportError:
            _LOGGER.warning("river not installed — drift forecast disabled")
            self._river_ok = False

    def load_state(self, stored: dict[str, Any] | None) -> None:
        stored = stored or {}
        series = []
        for row in stored.get("series") or []:
            try:
                series.append(DriftPoint(day=str(row["day"]), value=float(row["value"])))
            except (KeyError, TypeError, ValueError):
                continue
        self.series = series[-HISTORY_KEEP:]
        blob = stored.get("models_b64")
        if blob:
            try:
                raw = base64.b64decode(blob.encode("ascii"))
                models = pickle.loads(raw)  # noqa: S301 — local HA store only
                self._hst = models.get("hst")
                self._hw = models.get("hw")
                self._river_ok = self._hst is not None and self._hw is not None
            except Exception:  # noqa: BLE001
                _LOGGER.warning("Failed to restore River models — rebuilding", exc_info=True)
                self._hst = None
                self._hw = None
                self._ensure_models()
                self._replay_models()
        else:
            self._ensure_models()
            self._replay_models()

    def dump_state(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "series": [p.as_dict() for p in self.series[-HISTORY_KEEP:]],
        }
        if self._river_ok and self._hst is not None and self._hw is not None:
            try:
                blob = pickle.dumps({"hst": self._hst, "hw": self._hw})
                payload["models_b64"] = base64.b64encode(blob).decode("ascii")
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Could not pickle River models", exc_info=True)
        return payload

    def _replay_models(self) -> None:
        if not self._river_ok or not self.series:
            return
        self._hst = None
        self._hw = None
        self._ensure_models()
        for point in self.series:
            self._learn_point(point.value, features=None, score=False)

    def _feature_dict(
        self,
        index: float,
        starts: float | None,
        runtime: float | None,
        maint: float | None,
        flow: float | None,
    ) -> dict[str, float]:
        return {
            "index": float(index),
            "starts": float(starts or 0.0),
            "runtime": float(runtime or 0.0),
            "maint": float(maint or 0.0),
            "flow": float(flow or 0.0),
        }

    def _score_and_learn_hst(self, features: dict[str, float], *, score: bool) -> float | None:
        if not self._river_ok or self._hst is None:
            return None
        anomaly = None
        try:
            if score and len(self.series) >= MIN_ANOMALY_POINTS:
                anomaly = float(self._hst.score_one(features))
            self._hst.learn_one(features)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("River HST learn/score failed", exc_info=True)
        return anomaly

    def _learn_hw(self, value: float) -> None:
        if not self._river_ok or self._hw is None:
            return
        try:
            self._hw.learn_one(float(value))
        except Exception:  # noqa: BLE001
            _LOGGER.debug("River HoltWinters learn failed", exc_info=True)

    def _learn_point(
        self, value: float, features: dict[str, float] | None, *, score: bool
    ) -> float | None:
        """Used when replaying history — train both models."""
        feats = features or {"index": float(value)}
        anomaly = self._score_and_learn_hst(feats, score=score)
        self._learn_hw(value)
        return anomaly

    def observe(
        self,
        *,
        day: str,
        starts_per_day: float | None,
        runtime_per_start_min: float | None,
        hours_since_maintenance: float | None,
        flow_deficit_k: float | None,
    ) -> DriftResult:
        index = compute_drift_index(
            starts_per_day=starts_per_day,
            runtime_per_start_min=runtime_per_start_min,
            hours_since_maintenance=hours_since_maintenance,
            flow_deficit_k=flow_deficit_k,
        )
        feats = self._feature_dict(
            index, starts_per_day, runtime_per_start_min, hours_since_maintenance, flow_deficit_k
        )

        if self.series and self.series[-1].day == day:
            # Intraday: refresh index + HST, do not re-feed HoltWinters
            self.series[-1] = DriftPoint(day=day, value=index)
            anomaly = self._score_and_learn_hst(feats, score=True)
        else:
            anomaly = self._score_and_learn_hst(feats, score=True)
            self._learn_hw(index)
            self.series.append(DriftPoint(day=day, value=index))
            self.series = self.series[-HISTORY_KEEP:]

        return self._result(anomaly)

    def _forecast(self, horizon: int) -> list[float]:
        if not self._river_ok or len(self.series) < MIN_FORECAST_POINTS:
            return self._linear_forecast(horizon)
        try:
            preds = [float(v) for v in self._hw.forecast(horizon)]
            return [round(_clamp(v, 0.0, 100.0), 1) for v in preds]
        except Exception:  # noqa: BLE001
            return self._linear_forecast(horizon)

    def _linear_forecast(self, horizon: int) -> list[float]:
        vals = [p.value for p in self.series[-14:]]
        if len(vals) < 2:
            base = vals[-1] if vals else 0.0
            return [round(base, 1)] * horizon
        n = len(vals)
        xs = list(range(n))
        mean_x = sum(xs) / n
        mean_y = sum(vals) / n
        var_x = sum((x - mean_x) ** 2 for x in xs) or 1.0
        slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, vals, strict=True)) / var_x
        intercept = mean_y - slope * mean_x
        out = []
        for h in range(1, horizon + 1):
            out.append(round(_clamp(intercept + slope * (n - 1 + h), 0.0, 100.0), 1))
        return out

    def _days_to_threshold(self, forecast: list[float], index: float) -> int | None:
        if index >= DRIFT_ALERT:
            return 0
        for i, v in enumerate(forecast, start=1):
            if v >= DRIFT_ALERT:
                return i
        if len(self.series) >= 3:
            # extrapolate beyond horizon with last slope
            recent = [p.value for p in self.series[-7:]]
            slope = (recent[-1] - recent[0]) / max(len(recent) - 1, 1)
            if slope <= 0.05:
                return None
            days = math.ceil((DRIFT_ALERT - index) / slope)
            return int(days) if 0 < days <= 90 else None
        return None

    def _result(self, anomaly: float | None) -> DriftResult:
        index = self.series[-1].value if self.series else None
        samples = len(self.series)
        forecast_vals = self._forecast(FORECAST_HORIZON) if index is not None else []
        f7 = forecast_vals[6] if len(forecast_vals) >= 7 else None
        f14 = forecast_vals[13] if len(forecast_vals) >= 14 else None
        days = self._days_to_threshold(forecast_vals, index or 0.0) if index is not None else None
        status, label, summary, problem = _status_for(index, anomaly, samples)
        if days is not None and status == "ok" and days <= 14:
            summary = (
                f"Indice {index:.0f}/100 — seuil d'alerte estimé dans ~{days} j "
                f"(prévision 7 j : {f7 if f7 is not None else '—'})."
            )
            if days <= 7:
                status, label, problem = "alert", "Dérive anticipée", True

        # Build dated forecast from tomorrow
        forecast_points: list[dict[str, Any]] = []
        if self.series and forecast_vals:
            from datetime import date, timedelta

            try:
                start = date.fromisoformat(self.series[-1].day) + timedelta(days=1)
            except ValueError:
                start = None
            if start is not None:
                for i, val in enumerate(forecast_vals):
                    forecast_points.append(
                        {"day": (start + timedelta(days=i)).isoformat(), "value": val}
                    )

        return DriftResult(
            index=index,
            anomaly_score=round(anomaly, 3) if anomaly is not None else None,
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
        )

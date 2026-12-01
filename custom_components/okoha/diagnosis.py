"""Diagnostics & Predictive Warnings for OkoHA (FR).

Adapted from dominikamann/oekofen-pellematic-compact diagnostics to Modbus
signals available on a typical Ökofen install: cycles, burner hours, outdoor
temp, circuit flow/setpoint/pump, boiler state, error register.
Fouling via flue-gas fan is skipped when that sensor is absent.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# --- thresholds (same spirit as pellematic-compact) ---
WINDOW_DAYS = 7
MIN_WINDOW_DAYS = 2
MIN_STARTS_FOR_RUNTIME = 3
STARTS_NOTICE = 10
STARTS_INEFFICIENT = 15
RUNTIME_NOTICE_MIN = 60
RUNTIME_INEFFICIENT_MIN = 30

MAINTENANCE_HOURS = 1800
MAINTENANCE_DAYS = 365

FLOW_DEFICIT_K = 5.0
FLOW_DEFICIT_SECONDS = 4 * 3600
FLOW_MIN_SET = 20.0

AMBIENT_MAX_PLAUSIBLE = 45.0
AMBIENT_MAX_RISE_PER_HOUR = 6.0
AMBIENT_SUN_DAYS = 3
AMBIENT_WINDOW_DAYS = 30

DAY = 86400

STATUS_OK = "ok"
STATUS_NOTICE = "notice"
STATUS_INEFFICIENT = "inefficient"
STATUS_MAINTENANCE_DUE = "maintenance_due"
STATUS_WARNING = "warning"
STATUS_FAULT = "fault"

STATUS_RANK = {
    STATUS_OK: 0,
    STATUS_NOTICE: 1,
    STATUS_INEFFICIENT: 2,
    STATUS_MAINTENANCE_DUE: 3,
    STATUS_WARNING: 4,
    STATUS_FAULT: 5,
}
PROBLEM_FROM = STATUS_MAINTENANCE_DUE

FAULT = "fault"
BOILER_MESSAGE = "boiler_message"
MAINTENANCE_DUE = "maintenance_due"
SHORT_CYCLING = "short_cycling"
FLOW_TEMPERATURE_LOW = "flow_temperature_low"
OUTSIDE_SENSOR_SUN = "outside_sensor_sun"
DRIFT_ANOMALY = "drift_anomaly"
DRIFT_FORECAST = "drift_forecast"

MESSAGES_FR = {
    FAULT: "Chaudière en défaut : {value}",
    BOILER_MESSAGE: "Message de la chaudière : {value}",
    MAINTENANCE_DUE: "Entretien nécessaire ({value}) — appuyer ensuite sur « Entretien effectué »",
    SHORT_CYCLING: "Cycles courts ({value}) — vérifier l'hystérésis du ballon, la durée minimale et la courbe de chauffe",
    FLOW_TEMPERATURE_LOW: "Départ {value} K sous la consigne depuis des heures — vérifier vanne, circulateur et chaudière",
    OUTSIDE_SENSOR_SUN: "Sonde extérieure incohérente {value} jours (soleil ?) — l'ombrager ou la déplacer au nord",
    DRIFT_ANOMALY: "Anomalie de dérive détectée (score {value}) — comportement hors de la norme apprise",
    DRIFT_FORECAST: "Prévision de dérive : seuil d'alerte estimé dans {value} j",
}

TITLES_FR = {
    FAULT: "Défaut",
    BOILER_MESSAGE: "Message chaudière",
    MAINTENANCE_DUE: "Entretien nécessaire",
    SHORT_CYCLING: "Cycles courts",
    FLOW_TEMPERATURE_LOW: "Température de départ trop basse",
    OUTSIDE_SENSOR_SUN: "Sonde extérieure au soleil",
    DRIFT_ANOMALY: "Anomalie de dérive",
    DRIFT_FORECAST: "Dérive anticipée",
}

STATUS_LABELS_FR = {
    STATUS_OK: "OK",
    STATUS_NOTICE: "À surveiller",
    STATUS_INEFFICIENT: "Inefficace",
    STATUS_MAINTENANCE_DUE: "Entretien dû",
    STATUS_WARNING: "Alerte",
    STATUS_FAULT: "Défaut",
}


@dataclass
class Finding:
    code: str
    component: str
    status: str
    value: Any
    message: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DiagnosisResult:
    status: str = STATUS_OK
    status_label: str = STATUS_LABELS_FR[STATUS_OK]
    summary: str = "Aucun message"
    messages: list[str] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    problem: bool = False
    starts_per_day: float | None = None
    runtime_per_start_min: float | None = None
    hours_since_maintenance: float | None = None
    days_since_maintenance: int | None = None
    flow_deficit_k: float | None = None
    sun_days: int = 0


def _msg(code: str, value: Any) -> str:
    template = MESSAGES_FR.get(code, "{value}")
    return template.format(value=value)


def _finding(code: str, status: str, value: Any, component: str = "system") -> Finding:
    return Finding(
        code=code,
        component=component,
        status=status,
        value=value,
        message=_msg(code, value),
    )


def rolling_cycling(
    day_rows: list[dict[str, Any]],
    *,
    today_starts: float,
    today_hours: float,
    today_iso: str,
) -> tuple[float | None, float | None, int]:
    """7-day average starts/day and minutes/start. Returns (starts, minutes, days)."""
    by_day: dict[str, dict[str, float]] = {}
    for row in day_rows:
        day = str(row.get("day") or "")
        if not day:
            continue
        by_day[day] = {
            "starts": float(row.get("starts") or 0.0),
            "hours": float(row.get("hours") or 0.0),
        }
    by_day[today_iso] = {"starts": float(today_starts), "hours": float(today_hours)}
    rows = sorted(by_day.items(), key=lambda x: x[0])[-WINDOW_DAYS:]
    if not rows:
        return None, None, 0
    days = len(rows)
    starts_sum = sum(r["starts"] for _, r in rows)
    hours_sum = sum(r["hours"] for _, r in rows)
    starts_per_day = starts_sum / days
    runtime = None
    if starts_sum >= MIN_STARTS_FOR_RUNTIME:
        runtime = (hours_sum * 60.0) / starts_sum
    return round(starts_per_day, 2), (round(runtime, 1) if runtime is not None else None), days


def evaluate_diagnosis(
    *,
    boiler_code: int | None,
    boiler_status_text: str,
    error_text: str | None,
    burner_hours: float | None,
    maintenance_hours_base: float | None,
    maintenance_ts: float | None,
    now_ts: float,
    day_rows: list[dict[str, Any]],
    today_starts: float,
    today_hours: float,
    today_iso: str,
    flow_deficit_seconds: float,
    flow_deficit_k: float | None,
    sun_days: int,
    drift_anomaly_score: float | None = None,
    drift_days_to_threshold: int | None = None,
    drift_status: str | None = None,
) -> DiagnosisResult:
    findings: list[Finding] = []

    if boiler_code == 11:
        findings.append(
            _finding(FAULT, STATUS_FAULT, boiler_status_text or "Défaut", "pe1")
        )

    if error_text:
        cleaned = error_text.strip()
        if cleaned and cleaned not in ("0", "0.0", "none", "None", "unknown", "unavailable"):
            findings.append(_finding(BOILER_MESSAGE, STATUS_WARNING, cleaned, "error"))

    starts_per_day, runtime_min, days = rolling_cycling(
        day_rows,
        today_starts=today_starts,
        today_hours=today_hours,
        today_iso=today_iso,
    )
    if days >= MIN_WINDOW_DAYS and starts_per_day is not None:
        inefficient = starts_per_day > STARTS_INEFFICIENT or (
            runtime_min is not None and runtime_min < RUNTIME_INEFFICIENT_MIN
        )
        notice = starts_per_day > STARTS_NOTICE or (
            runtime_min is not None and runtime_min < RUNTIME_NOTICE_MIN
        )
        if inefficient or notice:
            parts = [f"{starts_per_day:.1f} dém./j"]
            if runtime_min is not None:
                parts.append(f"{runtime_min:.0f} min/cycle")
            findings.append(
                _finding(
                    SHORT_CYCLING,
                    STATUS_INEFFICIENT if inefficient else STATUS_NOTICE,
                    ", ".join(parts),
                    "pe1",
                )
            )

    hours_since = None
    days_since = None
    if burner_hours is not None and maintenance_hours_base is not None:
        hours_since = round(max(0.0, burner_hours - maintenance_hours_base), 1)
    if maintenance_ts is not None:
        days_since = int((now_ts - maintenance_ts) // DAY)
    maint_hit = False
    maint_parts: list[str] = []
    if hours_since is not None and hours_since >= MAINTENANCE_HOURS:
        maint_hit = True
        maint_parts.append(f"{hours_since:.0f} h pleine charge")
    if days_since is not None and days_since >= MAINTENANCE_DAYS:
        maint_hit = True
        maint_parts.append(f"{days_since} j")
    if maint_hit:
        findings.append(
            _finding(MAINTENANCE_DUE, STATUS_MAINTENANCE_DUE, " · ".join(maint_parts), "pe1")
        )

    if flow_deficit_seconds >= FLOW_DEFICIT_SECONDS and flow_deficit_k is not None:
        findings.append(
            _finding(
                FLOW_TEMPERATURE_LOW,
                STATUS_WARNING,
                f"{flow_deficit_k:.1f}",
                "hk1",
            )
        )

    if sun_days >= AMBIENT_SUN_DAYS:
        findings.append(
            _finding(OUTSIDE_SENSOR_SUN, STATUS_NOTICE, str(sun_days), "system")
        )

    if drift_anomaly_score is not None and drift_anomaly_score >= 0.6:
        findings.append(
            _finding(
                DRIFT_ANOMALY,
                STATUS_WARNING if drift_anomaly_score >= 0.85 else STATUS_NOTICE,
                f"{drift_anomaly_score:.2f}",
                "ml",
            )
        )
    if (
        drift_days_to_threshold is not None
        and 0 < drift_days_to_threshold <= 14
        and drift_status in ("alert", "fault")
    ):
        findings.append(
            _finding(DRIFT_FORECAST, STATUS_WARNING, str(drift_days_to_threshold), "ml")
        )

    status = STATUS_OK
    for f in findings:
        if STATUS_RANK.get(f.status, 0) > STATUS_RANK.get(status, 0):
            status = f.status

    messages = [f.message for f in findings]
    summary = messages[0] if messages else "Aucun message"
    return DiagnosisResult(
        status=status,
        status_label=STATUS_LABELS_FR.get(status, status),
        summary=summary,
        messages=messages,
        findings=[f.as_dict() for f in findings],
        problem=STATUS_RANK[status] >= STATUS_RANK[PROBLEM_FROM],
        starts_per_day=starts_per_day,
        runtime_per_start_min=runtime_min,
        hours_since_maintenance=hours_since,
        days_since_maintenance=days_since,
        flow_deficit_k=flow_deficit_k,
        sun_days=sun_days,
    )

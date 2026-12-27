"""Create a durable 120-day historical training baseline for Coach OS."""
from __future__ import annotations

import html
import json
import os
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

import requests

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SECRET_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "").strip() or "claude-haiku-4-5-20251001"
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
COACH_EMAIL_TO = os.environ.get("COACH_EMAIL_TO", "")
COACH_EMAIL_FROM = os.environ.get("COACH_EMAIL_FROM", "")
DAYS = 120
TIMEOUT = 30

FIELDS = (
    "activity_id,start_local,sport,name,distance_km,duration_min,moving_min,"
    "pace_min_per_km,avg_speed_kmh,avg_hr,max_hr,avg_power,norm_power,max_power,"
    "max_20min_power,avg_cadence,elevation_gain_m,calories,training_load,"
    "aerobic_te,anaerobic_te,training_effect_label,hr_zone1_s,hr_zone2_s,"
    "hr_zone3_s,hr_zone4_s,hr_zone5_s,lap_count,rpe,feel,recovery_hr,"
    "avg_temperature_c,avg_respiration,body_battery_change,swim_pace_min_per_100m,"
    "avg_swolf,avg_strokes_per_length,pool_length,has_details"
)


class WorkerError(RuntimeError):
    pass


def supabase(method: str, table: str, *, params=None, payload=None, prefer=None):
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    try:
        response = requests.request(
            method, f"{SUPABASE_URL}/rest/v1/{table}",
            headers=headers, params=params, json=payload, timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise WorkerError(f"Supabase request failed ({type(exc).__name__})") from None
    if not response.ok:
        raise WorkerError(f"Supabase {method} {table} returned HTTP {response.status_code}")
    return response.json() if response.text else None


def _number(row: dict[str, Any], key: str):
    value = row.get(key)
    if value is None:
        return None
    try:
        value = float(value)
        return value if value == value and abs(value) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _round(value, digits=1):
    return round(value, digits) if value is not None else None


def build_baseline(rows: list[dict[str, Any]], start_date: str, end_date: str) -> dict[str, Any]:
    """Build deterministic aggregates without inventing missing metrics."""
    by_sport: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_month_sport: dict[str, list[dict[str, Any]]] = defaultdict(list)
    valid = []
    for row in rows:
        day = str(row.get("start_local") or "")[:10]
        if not day:
            continue
        item = {
            "date": day,
            "sport": str(row.get("sport") or "okänt"),
            "name": row.get("name"),
            "distance_km": _number(row, "distance_km"),
            "duration_min": _number(row, "duration_min"),
            "moving_min": _number(row, "moving_min"),
            "pace_min_per_km": _number(row, "pace_min_per_km"),
            "swim_pace_min_per_100m": _number(row, "swim_pace_min_per_100m"),
            "avg_hr": _number(row, "avg_hr"),
            "max_hr": _number(row, "max_hr"),
            "avg_power": _number(row, "avg_power"),
            "norm_power": _number(row, "norm_power"),
            "training_load": _number(row, "training_load"),
            "aerobic_te": _number(row, "aerobic_te"),
            "anaerobic_te": _number(row, "anaerobic_te"),
            "elevation_gain_m": _number(row, "elevation_gain_m"),
            "has_details": row.get("has_details"),
        }
        valid.append(item)
        by_sport[item["sport"]].append(item)
        by_month_sport[f'{day[:7]} | {item["sport"]}'].append(item)

    def stats(items):
        durations = [x["duration_min"] for x in items if x["duration_min"] is not None]
        distances = [x["distance_km"] for x in items if x["distance_km"] is not None]
        loads = [x["training_load"] for x in items if x["training_load"] is not None]
        hrs = [x["avg_hr"] for x in items if x["avg_hr"] is not None]
        paces = [x["pace_min_per_km"] for x in items if x["pace_min_per_km"] is not None]
        swim_paces = [x["swim_pace_min_per_100m"] for x in items if x["swim_pace_min_per_100m"] is not None]
        return {
            "sessions": len(items),
            "total_duration_min": _round(sum(durations), 1),
            "total_distance_km": _round(sum(distances), 2),
            "median_duration_min": _round(median(durations), 1) if durations else None,
            "median_distance_km": _round(median(distances), 2) if distances else None,
            "median_avg_hr_bpm": _round(median(hrs), 1) if hrs else None,
            "median_run_pace_min_per_km": _round(median(paces), 2) if paces else None,
            "median_swim_pace_min_per_100m": _round(median(swim_paces), 2) if swim_paces else None,
            "total_reported_training_load": _round(sum(loads), 1) if loads else None,
            "sessions_with_details": sum(1 for x in items if x["has_details"] is True),
        }

    return {
        "period": {"start": start_date, "end": end_date, "days": DAYS},
        "total_sessions": len(valid),
        "sessions_with_details": sum(1 for x in valid if x["has_details"] is True),
        "by_sport": {sport: stats(items) for sport, items in sorted(by_sport.items())},
        "by_month_and_sport": {key: stats(items) for key, items in sorted(by_month_sport.items())},
        # Compact per-session evidence allows the model to spot patterns without raw Garmin payloads.
        "sessions": valid,
    }


def ask_claude(today: date, baseline: dict[str, Any]) -> str:
    prompt = f"""Du är en noggrann, datakritisk uthållighetscoach inför IRONMAN 70.3 Jönköping den 11 juli 2027 (1,9 km simning, 90 km cykel, 21,1 km löpning).
Gör en historisk baslinje av alla pass som finns i Garmin-data under perioden i underlaget. Svara på svenska.

Regler:
- Underlaget är källan. Hitta inte på data, träningszoner, FTP, mål eller fysiologiska slutsatser.
- Skilj på noll, saknat värde och ofullständigt historiskt underlag.
- Jämför bara pass inom samma sport; distans, längd och passupplägg ska vara någorlunda jämförbara.
- Använd antal pass och medianer där det är möjligt. Säg till när urvalet är för litet.
- Månadstrender ska ta hänsyn till olika antal pass per månad. Skilj volym från intensitet.
- Pace är min/km för löpning och min/100 m för simning; jämför inte mellan sporter.
- Garmin Training Load/Training Effect är Garmin-mått, inte medicinska eller säkra fysiologiska slutsatser.
- Om fält saknas, säg det. Inga generiska lovord och inga diagnoser.

Rapportstruktur:
## 1. Datatäckning
Datumintervall, antal pass, vilka sporter och hur många pass saknar detaljer.
## 2. Historisk träningsprofil
Volym och frekvens per sport, månad för månad där data räcker.
## 3. Jämförelsevärden framåt
Konkreta medianer/intervall per sport som framtida pass kan jämföras med. Ange antal pass bakom varje värde.
## 4. Mönster och begränsningar
Endast mönster som faktiskt stöds av datan; flagga datagap.
## 5. Hur coachen ska använda baslinjen
Regler för framtida jämförelser, inklusive att välja liknande pass och undvika falsk precision.

DATUM FÖR RAPPORTEN: {today.isoformat()}
HISTORISK GARMIN-DATA (sammanfattningar och samtliga pass):
{json.dumps(baseline, ensure_ascii=False, separators=(",", ":"), default=str)}
"""
    try:
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": CLAUDE_MODEL, "max_tokens": 2800, "messages": [{"role": "user", "content": prompt}]},
            timeout=120,
        )
    except requests.RequestException as exc:
        raise WorkerError(f"Claude API request failed ({type(exc).__name__})") from None
    if not response.ok:
        try:
            error = response.json().get("error", {})
            detail = f'{error.get("type", "unknown")}: {str(error.get("message", "no details"))[:250]}'
        except (ValueError, AttributeError):
            detail = "unreadable error"
        raise WorkerError(f"Claude API returned HTTP {response.status_code} ({detail})")
    report = "\n\n".join(
        block.get("text", "").strip()
        for block in response.json().get("content", [])
        if block.get("type") == "text"
    ).strip()
    if not report:
        raise WorkerError("Claude returned an empty baseline")
    return report


def send_email(title: str, report: str):
    if not (RESEND_API_KEY and COACH_EMAIL_TO and COACH_EMAIL_FROM):
        print("Email skipped: Resend settings are not configured.")
        return
    body = html.escape(report)
    body = re.sub(r"^###? (.+)$", r"<h2>\1</h2>", body, flags=re.M)
    body = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", body)
    body = body.replace("\n\n", "</p><p>").replace("\n", "<br>")
    content = f'<div style="background:#0b1722;padding:28px;font-family:Arial,sans-serif;color:#e5edf3"><div style="max-width:680px;margin:auto;background:#102433;border:1px solid #29495b;border-radius:14px;padding:26px"><div style="color:#8cecff;font-size:12px;letter-spacing:2px">COACH OS · HISTORISK BASLINJE</div><h1 style="color:#8cecff;font-size:24px">{html.escape(title)}</h1><p>{body}</p></div></div>'
    try:
        response = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {RESEND_API_KEY}", "Content-Type": "application/json"},
            json={"from": COACH_EMAIL_FROM, "to": [COACH_EMAIL_TO], "subject": title, "text": report, "html": content},
            timeout=30,
        )
        if response.ok:
            print("Historical baseline email sent.")
        else:
            print(f"Resend email failed: HTTP {response.status_code}", file=sys.stderr)
    except requests.RequestException as exc:
        print(f"Resend request failed ({type(exc).__name__}).", file=sys.stderr)


def run() -> int:
    missing = [name for name, value in (
        ("SUPABASE_URL", SUPABASE_URL),
        ("SUPABASE_SECRET_KEY", SUPABASE_KEY),
        ("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY),
    ) if not value]
    if missing:
        raise WorkerError("Missing required environment variables: " + ", ".join(missing))

    today = date.today()
    start = today - timedelta(days=DAYS - 1)
    title = f"Historisk träningsbaslinje – {today.isoformat()}"
    existing = supabase("GET", "coach_messages", params={
        "select": "title", "kind": "eq.vecka", "title": f"eq.{title}", "limit": "1",
    })
    if existing:
        print("Historical baseline already exists for today; skipping to prevent duplicates.")
        return 0

    rows = supabase("GET", "activity_overview", params={
        "select": FIELDS,
        "start_local": f"gte.{start.isoformat()}",
        "order": "start_local.asc",
        "limit": "500",
    }) or []
    if not rows:
        raise WorkerError(f"No activities found from {start.isoformat()} onward; baseline not created.")

    baseline = build_baseline(rows, start.isoformat(), today.isoformat())
    report = ask_claude(today, baseline)
    metrics = {
        "period_start": start.isoformat(),
        "period_end": today.isoformat(),
        "days": DAYS,
        "total_sessions": baseline["total_sessions"],
        "sessions_with_details": baseline["sessions_with_details"],
        "sport_count": len(baseline["by_sport"]),
        "source": "activity_overview",
    }
    supabase("POST", "coach_messages", payload={
        "kind": "vecka", "title": title, "body_md": report, "metrics": metrics,
    }, prefer="return=minimal")
    print(f"Historical baseline saved: {baseline['total_sessions']} activities, {start.isoformat()} to {today.isoformat()}.")
    send_email(title, report)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except WorkerError as exc:
        print(f"Historical baseline failed: {exc}", file=sys.stderr)
        raise SystemExit(1)

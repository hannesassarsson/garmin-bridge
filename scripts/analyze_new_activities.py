"""Analyze newly synced Garmin activities with Claude and publish Coach OS reports.

This worker is intentionally separate from Garmin Bridge's sync workflow. It never
contacts Garmin and only processes activities whose detail payload is available.
Required environment: SUPABASE_URL, SUPABASE_SECRET_KEY, ANTHROPIC_API_KEY, RESEND_API_KEY, COACH_EMAIL_TO, COACH_EMAIL_FROM.
Optional: CLAUDE_MODEL, MAX_ACTIVITIES_PER_RUN.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SECRET_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "").strip() or "claude-haiku-4-5-20251001"
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
COACH_EMAIL_TO = os.environ.get("COACH_EMAIL_TO", "")
COACH_EMAIL_FROM = os.environ.get("COACH_EMAIL_FROM", "")
MAX_ACTIVITIES_PER_RUN = max(1, min(int(os.environ.get("MAX_ACTIVITIES_PER_RUN", "5")), 10))
HTTP_TIMEOUT = 30
ANALYSIS_MAX_TOKENS = 1100

OVERVIEW_FIELDS = (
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


def _headers() -> dict[str, str]:
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }


def supabase(method: str, table: str, *, params: dict[str, str] | None = None,
             payload: Any = None, prefer: str | None = None) -> Any:
    headers = _headers()
    if prefer:
        headers["Prefer"] = prefer
    try:
        response = requests.request(
            method,
            f"{SUPABASE_URL}/rest/v1/{table}",
            headers=headers,
            params=params,
            json=payload,
            timeout=HTTP_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise WorkerError(f"Supabase {method} {table} request failed ({type(exc).__name__})") from None
    if not response.ok:
        raise WorkerError(f"Supabase {method} {table} returned HTTP {response.status_code}")
    if not response.text:
        return None
    return response.json()


def fetch_claude_report(activity: dict[str, Any], raw: dict[str, Any],
                        history: list[dict[str, Any]], health: list[dict[str, Any]]) -> str:
    prompt = f"""Du är min personliga tränare och dataanalytiker. Mitt mål är IRONMAN 70.3 Jönköping 2027 (1,9 km simning, 90 km cykel, 21,1 km löpning). Svara på svenska.

Analysera det nya passet utifrån de faktiska värdena nedan. Hitta inte på data och markera tydligt när något saknas. Tolka träningsbelastning och pulszoner försiktigt: sport, terräng, väder och mätfel kan påverka. Jämför med relevanta pass från de senaste fyra veckorna och använd återhämtningsdata om den finns. Ge inte medicinska diagnoser.

Skriv en kort men användbar Coach OS-rapport i Markdown med:
1. **Bedömning** – vad passet tränade och hur det verkar ha gått.
2. **Siffrorna bakom** – relevanta nyckeltal och jämförelse med liknande pass om det finns.
3. **Återhämtning** – sömn, HRV, vilopuls, Body Battery eller readiness om data finns; säg annars att det saknas.
4. **Vad gick bra / vad kan förbättras**.
5. **Nästa steg** – ett konkret råd för nästa pass eller återhämtning kopplat till 70.3-målet.
Håll det specifikt för detta pass. Undvik att föreslå hårt pass om återhämtningen ser svag ut.

NYTT PASS (activity_overview):
{json.dumps(activity, ensure_ascii=False, default=str)}

GARMIN-RÅDATA FÖR PASSET (summary, details och splits):
{json.dumps(raw, ensure_ascii=False, default=str)}

TIDIGARE PASS (senaste fyra veckorna, till jämförelse):
{json.dumps(history, ensure_ascii=False, default=str)}

ÅTERHÄMTNING (senaste sju dagarna):
{json.dumps(health, ensure_ascii=False, default=str)}
"""
    try:
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": ANTHROPIC_API_KEY,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": CLAUDE_MODEL,
                "max_tokens": ANALYSIS_MAX_TOKENS,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=90,
        )
    except requests.RequestException as exc:
        raise WorkerError(f"Claude API request failed ({type(exc).__name__})") from None
    if not response.ok:
        # Log only the upstream error type and a short message. Never log keys,
        # request bodies, or workout data.
        try:
            error_payload = response.json().get("error", {})
            error_type = str(error_payload.get("type", "unknown"))[:80]
            error_message = str(error_payload.get("message", "No error message returned"))[:300]
        except (ValueError, AttributeError):
            error_type = "unknown"
            error_message = "Anthropic did not return a readable error payload"
        raise WorkerError(
            f"Claude API returned HTTP {response.status_code} "
            f"({error_type}): {error_message}. Model configured: {CLAUDE_MODEL}"
        )
    result = response.json()
    text_parts = [
        block.get("text", "")
        for block in result.get("content", [])
        if block.get("type") == "text"
    ]
    report = "\n\n".join(part.strip() for part in text_parts if part.strip()).strip()
    if not report:
        raise WorkerError("Claude returned an empty report")
    return report


def run() -> int:
    missing = [name for name, value in (
        ("SUPABASE_URL", SUPABASE_URL),
        ("SUPABASE_SECRET_KEY", SUPABASE_KEY),
        ("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY),
    ) if not value]
    if missing:
        print("Missing required environment variables: " + ", ".join(missing), file=sys.stderr)
        return 2

    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=7)).isoformat()
    recent_activities = supabase(
        "GET", "activity_overview",
        params={
            "select": OVERVIEW_FIELDS,
            "start_local": f"gte.{since[:10]}",
            "has_details": "eq.true",
            "order": "start_local.desc",
            "limit": "40",
        },
    )
    if not recent_activities:
        print("No detailed recent activities to analyze.")
        return 0

    # Process oldest first so a busy week doesn't starve earlier workouts forever.
    recent_activities = list(reversed(recent_activities))
    ids = [int(row["activity_id"]) for row in recent_activities if row.get("activity_id") is not None]
    existing: set[int] = set()
    if ids:
        in_filter = "in.(" + ",".join(str(value) for value in ids) + ")"
        rows = supabase(
            "GET", "coach_messages",
            params={"select": "activity_id", "kind": "eq.pass", "activity_id": in_filter},
        )
        existing = {int(row["activity_id"]) for row in rows if row.get("activity_id") is not None}

    pending = [
        row for row in recent_activities
        if row.get("activity_id") is not None and int(row["activity_id"]) not in existing
    ][:MAX_ACTIVITIES_PER_RUN]
    if not pending:
        print("No new detailed activities; all recent sessions already have reports.")
        return 0

    history_since = (now - timedelta(days=28)).date().isoformat()
    history = supabase(
        "GET", "activity_overview",
        params={
            "select": OVERVIEW_FIELDS,
            "start_local": f"gte.{history_since}",
            "has_details": "eq.true",
            "order": "start_local.desc",
            "limit": "80",
        },
    )
    health_since = (now - timedelta(days=7)).date().isoformat()
    health = supabase(
        "GET", "health_overview",
        params={
            "select": "*",
            "day": f"gte.{health_since}",
            "order": "day.desc",
            "limit": "8",
        },
    )

    successes = 0
    for activity in pending:
        activity_id = int(activity["activity_id"])
        raw_rows = supabase(
            "GET", "activities",
            params={
                "select": "activity_id,summary,details,splits",
                "activity_id": f"eq.{activity_id}",
                "limit": "1",
            },
        )
        if not raw_rows:
            print(f"Activity {activity_id}: raw record missing; will retry next run.")
            continue

        comparison = [row for row in history if int(row.get("activity_id", -1)) != activity_id][:40]
        report = fetch_claude_report(activity, raw_rows[0], comparison, health)
        sport = str(activity.get("sport") or "träning").replace("_", " ")
        date_text = str(activity.get("start_local") or "")[:10]
        title = f"Passanalys: {sport} – {date_text}".strip(" –")
        metrics = {
            key: activity[key]
            for key in (
                "sport", "distance_km", "duration_min", "avg_hr", "max_hr",
                "avg_power", "norm_power", "training_load", "aerobic_te",
                "anaerobic_te", "pace_min_per_km", "swim_pace_min_per_100m",
            )
            if activity.get(key) is not None
        }
        # The unique activity_id + kind check above prevents normal duplicate runs.
        # Database trigger on coach_messages is responsible for sending the push notification.
        supabase(
            "POST", "coach_messages",
            payload={
                "kind": "pass",
                "title": title[:160],
                "body_md": report,
                "activity_id": activity_id,
                "metrics": metrics,
            },
            prefer="return=minimal",
        )
        successes += 1
        print(f"Created Coach OS report for activity {activity_id}.")

        # Email is an additional channel and must not break report/push delivery.
        if RESEND_API_KEY and COACH_EMAIL_TO and COACH_EMAIL_FROM:
            try:
                email_response = requests.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": f"Bearer {RESEND_API_KEY}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "from": COACH_EMAIL_FROM,
                        "to": [COACH_EMAIL_TO],
                        "subject": title,
                        "text": report,
                    },
                    timeout=30,
                )
                if email_response.ok:
                    print(f"Email sent for activity {activity_id}.")
                else:
                    print(f"Resend email failed for activity {activity_id}: HTTP {email_response.status_code}", file=sys.stderr)
            except requests.RequestException as exc:
                print(f"Resend email request failed for activity {activity_id} ({type(exc).__name__}).", file=sys.stderr)
        else:
            print("Email skipped: Resend settings are not configured.")

    print(f"Coach analysis finished: {successes}/{len(pending)} report(s) created.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except WorkerError as exc:
        print(f"Coach analysis failed: {exc}", file=sys.stderr)
        raise SystemExit(1)

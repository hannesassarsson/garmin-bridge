"""Create a daily Coach OS evening review."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta

from morning_check import (
    TZ, SUPABASE_URL, SUPABASE_KEY, ANTHROPIC_API_KEY, CLAUDE_MODEL,
    RESEND_API_KEY, COACH_EMAIL_TO, COACH_EMAIL_FROM, FORCE_RUN,
    WorkerError, supabase, fetch_calendars, COACH_STYLE, day_label, already_sent,
)

import requests

from email_formatting import markdown_to_email_html


def ask_evening(today, health, activities, calendar_events, calendar_failures):
    prompt = f"""Du är min personliga uthållighetscoach inför Ironman 70.3 Jönköping den 11 juli 2027.
Skriv en kort kvällsrapport på svenska för {today.isoformat()}. Håll dig strikt till data och hitta inte på värden.
Rapporten ska summera dagens träning och återhämtning samt hjälpa mig planera imorgon.

Regler:
- Skilj på pass som faktiskt finns i datan och antaganden.
- Om Garmin-synken saknas eller verkar ofullständig, säg det tydligt.
- Jämför belastning med de senaste dagarna när jämförelsen är relevant; dra inte säkra slutsatser från enstaka mätvärden.
- Om imorgon har ett långt arbetspass (cirka 10 timmar eller mer), föreslå vila eller högst 45 min lätt träning.
- Ingen hård träning två dagar i rad. Prioritera återhämtning och en hållbar Ironman-progression.

{COACH_STYLE}

Struktur:
- Första meningen: det viktigaste om dagen eller morgondagen (t.ex. tidig start, långt pass).
- **Idag:** planerat mot genomfört (gren, tid, distans), och om lugna pass faktiskt gick lugnt. Arbetsdagens längd.
- **Kroppen:** stress, Body Battery, sömn och HRV i natt (bara det som finns).
- **Imorgon:** arbetspass med tider och planerat pass med tid och kärnan i upplägget (watt/puls).
- **Ikväll:** ett eller två konkreta råd, t.ex. läggdags eller vad som ska förberedas.
- Saknas data eller en kalenderkälla: en kort rad sist.

ÅTERHÄMTNING (senaste 8 dagar):
{health}

TRÄNING (senaste 14 dagar):
{activities}

KALENDERHÄNDELSER (idag och imorgon):
{calendar_events}

KALENDERKÄLLOR SOM INTE KUNDE HÄMTAS:
{calendar_failures}

Avsluta med en kort, peppande mening om vad dagen byggde mot Jönköping."""
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": CLAUDE_MODEL, "max_tokens": 1300, "messages": [{"role": "user", "content": prompt}]},
            timeout=90,
        )
    except requests.RequestException as exc:
        raise WorkerError(f"Claude API request failed ({type(exc).__name__})") from None
    if not r.ok:
        try:
            err = r.json().get("error", {})
            detail = f"{str(err.get('type', 'unknown'))}: {str(err.get('message', 'no details'))[:250]}"
        except (ValueError, AttributeError):
            detail = "unreadable error"
        raise WorkerError(f"Claude API returned HTTP {r.status_code} ({detail})")
    report = "\n\n".join(b.get("text", "").strip() for b in r.json().get("content", []) if b.get("type") == "text").strip()
    if not report:
        raise WorkerError("Claude returned an empty report")
    return report


def send_email(title, report):
    if not (RESEND_API_KEY and COACH_EMAIL_TO and COACH_EMAIL_FROM):
        print("Email skipped: Resend settings are not configured.")
        return
    try:
        response = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {RESEND_API_KEY}", "Content-Type": "application/json"},
            json={
                "from": COACH_EMAIL_FROM,
                "to": [COACH_EMAIL_TO],
                "subject": title,
                "text": report,
                "html": markdown_to_email_html(report, title, "COACH OS · KVÄLLSRAPPORT"),
            },
            timeout=30,
        )
        if response.ok:
            print("Coach OS report email sent.")
        else:
            print(f"Resend email failed: HTTP {response.status_code}", file=sys.stderr)
    except requests.RequestException as exc:
        print(f"Resend request failed ({type(exc).__name__}).", file=sys.stderr)

def run():
    missing = [name for name, value in (("SUPABASE_URL", SUPABASE_URL), ("SUPABASE_SECRET_KEY", SUPABASE_KEY), ("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY)) if not value]
    if missing:
        raise WorkerError("Missing required environment variables: " + ", ".join(missing))
    now = datetime.now(TZ)
    # Accept a late GitHub schedule up to midnight; once per day.
    if not FORCE_RUN and not (19 <= now.hour <= 23):
        print(f"Outside evening window ({now:%H:%M} Europe/Stockholm); skipping.")
        return 0
    today = now.date()
    title = f"Kvällscheck – {day_label(today)}"
    if already_sent("kvall", today):
        print("Evening report already exists for today; skipping to prevent duplicates.")
        return 0

    health = supabase("GET", "health_overview", params={"select": "*", "day": f"gte.{(today - timedelta(days=7)).isoformat()}", "order": "day.desc", "limit": "8"}) or []
    activities = supabase("GET", "activity_overview", params={"select": "*", "start_local": f"gte.{(today - timedelta(days=14)).isoformat()}", "order": "start_local.desc", "limit": "40"}) or []
    calendar_events, failures = fetch_calendars(today)
    report = ask_evening(today, health, activities, calendar_events, failures)
    supabase("POST", "coach_messages", payload={"kind": "kvall", "title": title, "body_md": report, "metrics": {"date": today.isoformat(), "health_days": len(health), "recent_activities": len(activities), "calendar_sources_failed": len(failures), "manual_test": FORCE_RUN}}, prefer="return=minimal")
    print("Evening report saved to coach_messages.")
    send_email(title, report)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except WorkerError as exc:
        print(f"Evening check failed: {exc}", file=sys.stderr)
        raise SystemExit(1)

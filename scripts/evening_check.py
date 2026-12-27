"""Create a daily Coach OS evening review."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta

from morning_check import (
    TZ, SUPABASE_URL, SUPABASE_KEY, ANTHROPIC_API_KEY, CLAUDE_MODEL,
    RESEND_API_KEY, COACH_EMAIL_TO, COACH_EMAIL_FROM, FORCE_RUN,
    WorkerError, supabase, fetch_calendars,
)

import requests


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

Struktur:
1. **Dagen i korthet** – genomförda pass och verifierbara nyckeltal.
2. **Återhämtning** – sömn, HRV, vilopuls och readiness endast om tillgängliga.
3. **Vad det betyder** – balanserad tolkning av träningsbelastning.
4. **Imorgon** – kalenderåtaganden och ett konkret förslag på nästa pass med tid/längd/intensitet.
5. **Datakvalitet** – saknade data eller kalendrar.

ÅTERHÄMTNING (senaste 8 dagar):
{health}

TRÄNING (senaste 14 dagar):
{activities}

KALENDERHÄNDELSER (idag och imorgon):
{calendar_events}

KALENDERKÄLLOR SOM INTE KUNDE HÄMTAS:
{calendar_failures}

Avsluta med en konkret rekommendation för ikväll och en för imorgon. Var uppmuntrande men saklig."""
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
    import html
    body = html.escape(report)
    body = body.replace("\n\n", "</p><p>").replace("\n", "<br>")
    content = f'<div style="background:#0b1722;padding:28px;font-family:Arial,sans-serif;color:#e5edf3"><div style="max-width:680px;margin:auto;background:#102433;border:1px solid #29495b;border-radius:14px;padding:26px"><div style="color:#8cecff;font-size:12px;letter-spacing:2px">COACH OS · KVÄLLSRAPPORT</div><h1 style="color:#8cecff;font-size:24px">{html.escape(title)}</h1><p>{body}</p></div></div>'
    try:
        r = requests.post("https://api.resend.com/emails", headers={"Authorization": f"Bearer {RESEND_API_KEY}", "Content-Type": "application/json"},
            json={"from": COACH_EMAIL_FROM, "to": [COACH_EMAIL_TO], "subject": title, "text": report, "html": content}, timeout=30)
        if r.ok:
            print("Evening report email sent.")
        else:
            print(f"Resend email failed: HTTP {r.status_code}", file=sys.stderr)
    except requests.RequestException as exc:
        print(f"Resend request failed ({type(exc).__name__}).", file=sys.stderr)


def run():
    missing = [name for name, value in (("SUPABASE_URL", SUPABASE_URL), ("SUPABASE_SECRET_KEY", SUPABASE_KEY), ("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY)) if not value]
    if missing:
        raise WorkerError("Missing required environment variables: " + ", ".join(missing))
    now = datetime.now(TZ)
    if not FORCE_RUN and not (now.hour == 20 and 30 <= now.minute < 45):
        print(f"Outside evening window ({now:%H:%M} Europe/Stockholm); skipping.")
        return 0
    today = now.date()
    title = f"Kvällsrapport – {today.isoformat()}"
    existing = supabase("GET", "coach_messages", params={"select": "title", "kind": "eq.kvall", "title": f"eq.{title}", "limit": "1"})
    if existing:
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

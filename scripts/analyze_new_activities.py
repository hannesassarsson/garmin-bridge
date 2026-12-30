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
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "").strip() or "claude-sonnet-5-6"
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
COACH_EMAIL_TO = os.environ.get("COACH_EMAIL_TO", "")
def coach_sender(raw):
    """Show mails as "Coach OS 70.3 <coach@domain>" whatever address the secret holds.
    Resend accepts any local part on the verified domain."""
    from email.utils import formataddr, parseaddr
    addr = parseaddr(raw or "")[1]
    if "@" not in addr:
        return raw
    return formataddr(("Coach OS 70.3", "coach@" + addr.split("@", 1)[1]))


COACH_EMAIL_FROM = coach_sender(os.environ.get("COACH_EMAIL_FROM", ""))

MAX_ACTIVITIES_PER_RUN = max(1, min(int(os.environ.get("MAX_ACTIVITIES_PER_RUN", "5")), 10))
HTTP_TIMEOUT = 30
ANALYSIS_MAX_TOKENS = 1900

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



def _inline_markdown(text: str) -> str:
    """Convert a safe, small subset of Markdown to email-friendly HTML."""
    import html
    import re

    value = html.escape(text.strip(), quote=True)
    value = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", value)
    value = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", value)
    value = re.sub(r"`([^`]+)`", r'<code style="background:#eef3f7;padding:2px 5px;border-radius:4px;">\1</code>', value)
    return value


def markdown_to_email_html(report: str, title: str, activity: dict[str, Any]) -> str:
    """Render Coach OS Markdown as a responsive, email-client-friendly HTML report."""
    import html
    import re

    lines = report.splitlines()
    rendered: list[str] = []
    paragraph: list[str] = []
    in_list = False
    in_table = False

    def flush_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            text = " ".join(part.strip() for part in paragraph)
            rendered.append(
                '<p style="margin:0 0 14px;line-height:1.7;color:#d9e4ec;font-size:15px;">'
                + _inline_markdown(text) + "</p>"
            )
            paragraph = []

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            rendered.append("</ul>")
            in_list = False

    def close_table() -> None:
        nonlocal in_table
        if in_table:
            rendered.append("</tbody></table>")
            in_table = False

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            flush_paragraph()
            close_list()
            close_table()
            i += 1
            continue
        if line.startswith("|") and line.endswith("|"):
            flush_paragraph()
            close_list()
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells):
                i += 1
                continue
            if not in_table:
                rendered.append('<table role="presentation" cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse;margin:8px 0 18px;font-size:13px;">')
                rendered.append("<thead><tr>")
                for cell in cells:
                    rendered.append('<th align="left" style="padding:10px 8px;background:#153044;color:#8cecff;border:1px solid #29495b;">' + _inline_markdown(cell) + "</th>")
                rendered.append("</tr></thead><tbody>")
                in_table = True
            else:
                rendered.append("<tr>")
                for cell in cells:
                    rendered.append('<td style="padding:9px 8px;border:1px solid #29495b;color:#d9e4ec;vertical-align:top;">' + _inline_markdown(cell) + "</td>")
                rendered.append("</tr>")
            i += 1
            continue
        close_table()
        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        if heading:
            flush_paragraph()
            close_list()
            level = len(heading.group(1))
            if level == 1:
                style = "font-size:23px;line-height:1.3;color:#8cecff;margin:26px 0 12px;padding-bottom:8px;border-bottom:1px solid #29495b;"
            elif level == 2:
                style = "font-size:18px;line-height:1.35;color:#8cecff;margin:22px 0 10px;"
            else:
                style = "font-size:16px;line-height:1.35;color:#f1f7fb;margin:18px 0 8px;"
            rendered.append(f'<h{level} style="{style}">' + _inline_markdown(heading.group(2)) + f"</h{level}>")
            i += 1
            continue
        if re.fullmatch(r"[-*_]{3,}", line):
            flush_paragraph()
            close_list()
            rendered.append('<hr style="border:0;border-top:1px solid #29495b;margin:20px 0;">')
            i += 1
            continue
        if re.match(r"^[-*+]\s+", line):
            flush_paragraph()
            if not in_list:
                rendered.append('<ul style="padding-left:22px;margin:0 0 16px;color:#d9e4ec;">')
                in_list = True
            item = re.sub(r"^[-*+]\s+", "", line)
            rendered.append('<li style="padding:0 0 8px 3px;line-height:1.65;">' + _inline_markdown(item) + "</li>")
            i += 1
            continue
        close_list()
        paragraph.append(line)
        i += 1

    flush_paragraph()
    close_list()
    close_table()

    sport = str(activity.get("sport") or "Träning").replace("_", " ").strip().title()
    date_text = str(activity.get("start_local") or "")[:10]
    distance = activity.get("distance_km")
    duration = activity.get("duration_min")
    avg_hr = activity.get("avg_hr")
    summary_items = []
    for label, value, suffix in (
        ("DISTANS", distance, " km"),
        ("TID", duration, " min"),
        ("MEDELPULS", avg_hr, " bpm"),
    ):
        if value is not None:
            try:
                display = f"{float(value):.1f}".rstrip("0").rstrip(".") if isinstance(value, (int, float)) else str(value)
            except (TypeError, ValueError):
                display = str(value)
            summary_items.append(
                '<td width="33.3%" style="padding:12px 8px;background:#102433;border:1px solid #29495b;text-align:center;">'
                f'<div style="font-size:10px;letter-spacing:2px;color:#8ba8b8;">{html.escape(label)}</div>'
                f'<div style="font-size:20px;font-weight:700;color:#f1f7fb;margin-top:6px;">{html.escape(display + suffix)}</div></td>'
            )
    summary = '<table role="presentation" cellpadding="0" cellspacing="6" style="width:100%;margin:16px 0 22px;"><tr>' + "".join(summary_items) + "</tr></table>" if summary_items else ""
    safe_title = html.escape(title)
    safe_sport = html.escape(sport)
    safe_date = html.escape(date_text)
    content = "".join(rendered)
    return f"""<!doctype html>
<html lang="sv"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#071018;font-family:Arial,Helvetica,sans-serif;color:#d9e4ec;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#071018;padding:24px 10px;"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:680px;background:#0b1722;border:1px solid #203c4d;">
<tr><td style="padding:28px 26px 20px;background:#0e2230;border-bottom:3px solid #45d9ee;">
<div style="font-size:11px;letter-spacing:3px;font-weight:bold;color:#63e7f5;">COACH OS&nbsp; / &nbsp;TRÄNINGSRAPPORT</div>
<h1 style="font-size:27px;line-height:1.25;color:#f1f7fb;margin:14px 0 8px;">{safe_title}</h1>
<div style="font-size:14px;color:#9eb8c7;">{safe_sport}{(" &bull; " + safe_date) if date_text else ""}</div>
</td></tr>
<tr><td style="padding:8px 26px 28px;">{summary}{content}
<div style="margin-top:30px;padding-top:14px;border-top:1px solid #29495b;font-size:11px;line-height:1.6;color:#7895a6;">Coach OS · Automatisk träningsanalys baserad på tillgänglig Garmin-data. Tolkningar kan vara osäkra om underlaget är ofullständigt.</div>
</td></tr></table>
</td></tr></table></body></html>"""

def fetch_claude_report(activity: dict[str, Any], raw: dict[str, Any],
                        history: list[dict[str, Any]], health: list[dict[str, Any]],
                        baseline: str = "") -> str:
    prompt = f"""Du är Coach OS personliga triathloncoach och träningsanalytiker. Skriv på svenska och analysera passet i kontexten av målet IRONMAN 70.3 Jönköping den 11 juli 2027. Rapporten ska ha samma tydliga, personliga och konkreta upplägg som den manuella Claude-rapporten: stark rubrik, nyckeltal, coachreaktion, siffror/splits, jämförelse med liknande pass, dagens lärdom, koppling till 70.3 samt återhämtning och nästa steg.

GRUNDREGLER
- Använd endast data som faktiskt finns i JSON-underlaget. Hitta inte på splits, puls, zoner, jämförelser, passmål eller fysiologiska slutsatser.
- Skilj tydligt på fakta och tolkning. Om data saknas eller är osäker, säg det kort eller utelämna uppgiften.
- Kontrollera att distans, tid och tempo stämmer rimligt överens. Flagga möjliga GPS-fel, partiella varv och avvikande splits.
- Jämför bara med tidigare pass av samma sport och helst liknande distans eller typ. Använd datum, distans, tempo och puls bara om de finns. Om det inte finns bra jämförelser, säg det i stället för att hitta på.
- Använd Garmin Training Effect, Training Load och liknande som uppskattningar från Garmin, inte som medicinska eller fysiologiska bevis.
- Tolka inte pulszoner utan att känna till individuella zoner och passets avsedda intensitet.
- RPE: tolka endast om skalan framgår. HRV är vanligtvis ms och puls bpm; blanda aldrig ihop enheter. Body Battery-förändring är inte samma sak som ett slutvärde.
- Återhämtningsdata måste höra till rätt datum/natt. Natten efter passet var inte tillgänglig före passet.
- Dra aldrig medicinska slutsatser eller säg att användaren är fri från överträning. Undvik generiska lovord; ge en specifik reaktion som stöds av underlaget.
- Skriv personligt och coachande, men var saklig. Du får använda sparsamt med emojis i rubriken och coachreaktionen. Undvik onödigt försiktigt eller byråkratiskt språk.
- Rapporten ska vara innehållsrik och användbar, inte komprimeras till några få generiska meningar. Ta med split-tabellen när varvdata finns.

ANVÄND DENNA STRUKTUR OCH RUBRIKER:

# [En personlig, träffsäker rubrik som sammanfattar passets viktigaste egenskap]

Börja med en rad med 3–4 nyckeltal i formatet:
**Tempo:** ... | **Snittfart:** ... | **Distans:** ... | **Snittpuls:** ...
Ta bara med mått som är tillgängliga och relevanta för sporten. För cykel kan effekt ersätta tempo; för simning använd tempo per 100 m.

## Coachens reaktion
En kort, personlig reaktion på vad passet visar. Lyft den tydligaste konkreta observationen (t.ex. jämnt tempo, progressiv avslutning eller pulsutveckling) och förklara vad datan faktiskt stödjer. Om en avvikande split verkar orimlig, kalla inte automatiskt det en spurt.

## Siffrorna
Gör en liten Markdown-tabell med relevanta nyckeltal. För löpning/cykel: varv eller kilometer, tempo/fart och puls när de finns. För simning: intervaller/längder, tempo och puls när de finns. Inkludera tid, distans, snitt-/maxpuls, kadens, effekt, höjdmeter eller träningsbelastning endast när de tillför något och finns i datan. Om splits finns, gör en split-tabell med kolumner som passar datan. Skilj ut uppenbart partiella varv och nämn osäkerheter.

## Liknande pass
Jämför med upp till 2–3 relevanta tidigare pass. Skriv konkret i löpande text eller liten tabell, till exempel datum, distans, tempo och puls. Jämförelsen ska baseras på de faktiska historiska posterna som skickats in. Om jämförelserna inte är tillräckligt lika eller data saknas, säg det kort.

## Dagens lärdom
En kort men specifik lärdom från just det här passet. Undvik att bara upprepa siffrorna; förklara vad passet kan säga om genomförandet och vad som fortfarande inte går att avgöra.

## Kopplingen till 70.3
Knyt passet till en relevant del av målet IRONMAN 70.3 Jönköping. För löpning: löpekonomi/uthållighet/förmåga att hålla kontrollerad fart, men påstå bara det som datan stödjer. För cykel: uthållig effekt och jämn belastning. För simning: kontinuitet och tempo. Säg om kopplingen är begränsad av att passet är kort, saknar intensitetsmål eller saknar data.

## Återhämtning och nästa steg
Använd återhämtningsdata från rätt datum om den finns. Ge sedan ett konkret, proportionerligt råd för nästa pass eller återhämtning utifrån passets belastning och träningsfasen. Föreskriv inte hård träning utan tillräckligt underlag. Om du saknar relevant återhämtningsdata, säg det och ge ett försiktigt, praktiskt råd.

NYTT PASS (activity_overview):
{json.dumps(activity, ensure_ascii=False, default=str)}

GARMIN-RÅDATA FÖR PASSET (summary, details och splits):
{json.dumps(raw, ensure_ascii=False, default=str)}

HISTORISK BASLINJE (sparad i Coach OS, använd som långsiktig referens om tillgänglig):
{baseline or "Ingen historisk baslinjerapport hittades; dra inte slutsatser från en sådan."}

TIDIGARE PASS (senaste 90 dagarna, valda för jämförelse):
{json.dumps(history, ensure_ascii=False, default=str)}

ÅTERHÄMTNING (senaste sju dagarna):
{json.dumps(health, ensure_ascii=False, default=str)}"""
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

    history_since = (now - timedelta(days=90)).date().isoformat()
    history = supabase(
        "GET", "activity_overview",
        params={
            "select": OVERVIEW_FIELDS,
            "start_local": f"gte.{history_since}",
            "has_details": "eq.true",
            "order": "start_local.desc",
            "limit": "250",
        },
    )
    baseline_rows = supabase(
        "GET", "coach_messages",
        params={
            "select": "title,body_md,metrics",
            "kind": "eq.vecka",
            "title": "like.Historisk träningsbaslinje*",
            "order": "created_at.desc",
            "limit": "1",
        },
    )
    baseline_text = str(baseline_rows[0].get("body_md") or "") if baseline_rows else ""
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

        same_sport = [
            row for row in history
            if int(row.get("activity_id", -1)) != activity_id
            and str(row.get("sport") or "").lower() == str(activity.get("sport") or "").lower()
        ]
        target_distance = activity.get("distance_km")
        if target_distance is not None:
            def distance_gap(row):
                value = row.get("distance_km")
                try:
                    return abs(float(value) - float(target_distance)) if value is not None else float("inf")
                except (TypeError, ValueError):
                    return float("inf")
            same_sport.sort(key=distance_gap)
        comparison = (same_sport or history)[:40]
        report = fetch_claude_report(activity, raw_rows[0], comparison, health, baseline_text)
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
                        "html": markdown_to_email_html(report, title, activity),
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

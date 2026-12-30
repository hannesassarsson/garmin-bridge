"""Generate a data-grounded Ironman weekly plan every Sunday evening."""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from email_formatting import markdown_to_email_html

TZ = ZoneInfo("Europe/Stockholm")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SECRET_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "").strip() or "claude-haiku-4-5-20251001"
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

FORCE_RUN = os.environ.get("FORCE_RUN", "false").lower() == "true"
TIMEOUT = 25
CALENDARS = {
    **({"Gemensam kalender": os.environ["SHARED_CALENDAR_ICS_URL"]} if os.environ.get("SHARED_CALENDAR_ICS_URL", "").strip() else {}),
    "Arbetsschema": "https://arbetsschema-33dd26fe.vercel.app/XzJUuUWWgchOfY08.ics",
    "Studier": "https://cloud.timeedit.net/se_mau/web/ipastudent/ri666XQZ702Z5QQv4u001et6y6Yb00nQ1Yk1Y0gQ7078Z55ZQd6Z1l01ZB1Q87n7j8A4m48CBn035C4594F8359Ck482m47t9nBC979C8009CA.ics",
    "Träningskalender": "https://raw.githubusercontent.com/hannesassarsson/-training-calendar/main/training.ics",
}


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
        detail = " ".join(response.text.split())[:300]
        raise WorkerError(f"Supabase {method} {table} returned HTTP {response.status_code}: {detail}")
    return response.json() if response.text else None


def unfold_ics(text: str) -> list[str]:
    lines: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line.startswith((" ", "\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines


def parse_calendar_week(text: str, label: str, start: date, end: date) -> list[dict]:
    events = []
    current = None
    for line in unfold_ics(text):
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current is not None:
            start_value = current.get("DTSTART", "")
            end_value = current.get("DTEND", "")
            match = re.match(r"^(\d{8})(?:T(\d{6})Z?)?", start_value)
            if match:
                try:
                    event_day = datetime.strptime(match.group(1), "%Y%m%d").date()
                except ValueError:
                    current = None
                    continue
                if start <= event_day <= end:
                    def clock(value):
                        m = re.match(r"^\d{8}T(\d{6})Z?", value or "")
                        if not m:
                            return "heldag" if re.match(r"^\d{8}$", value or "") else "okänd tid"
                        return datetime.strptime(m.group(1), "%H%M%S").strftime("%H:%M")
                    events.append({
                        "calendar": label,
                        "date": event_day.isoformat(),
                        "summary": current.get("SUMMARY", "(utan titel)"),
                        "start": clock(start_value),
                        "end": clock(end_value),
                        "all_day": bool(re.match(r"^\d{8}$", start_value)),
                    })
            current = None
        elif current is not None and ":" in line:
            key, value = line.split(":", 1)
            key = key.split(";", 1)[0]
            current[key] = value.replace("\\,", ",").replace("\\;", ";").replace("\\n", " ")
    return sorted(events, key=lambda x: (x["date"], x["start"], x["calendar"]))


def fetch_calendars(start: date, end: date):
    events, failures = [], []
    for label, url in CALENDARS.items():
        try:
            response = requests.get(url, timeout=TIMEOUT)
            response.raise_for_status()
            events.extend(parse_calendar_week(response.text, label, start, end))
        except requests.RequestException as exc:
            failures.append(f"{label}: {type(exc).__name__}")
    return sorted(events, key=lambda x: (x["date"], x["start"])), failures


def ask_claude(today: date, start: date, end: date, health, activities, calendar_events, calendar_failures, previous_plan):
    week = start.isocalendar().week
    prompt = f"""Du är användarens personliga Ironman 70.3-coach och dataanalytiker. Tävlingsmål: IRONMAN 70.3 Jönköping den 11 juli 2027 (1,9 km sim, 90 km cykel, 21,1 km löp). Svara på svenska, peppande men sakligt och datakritiskt.

SKAPA VECKOPLAN FÖR ISO-VECKA {week}: {start.isoformat()} till {end.isoformat()}.
Dagens datum: {today.isoformat()}.

PLAN OCH FASER (följ denna plan om inte data/återhämtning kräver justering):
- Basfas v50–v12, 2026-12-07–2027-03-28: 5,5–7,5 timmar/vecka. Minst 1 simpass/vecka (2 när crawlkursen startar på våren); cykel 2–3 pass inklusive ett strukturerat pass, långpass cykel bygg mot 150 min i zon 2; löp 2–3 pass med långpass 75–100 min; CrossFit 1 pass; cirka 80% av tiden zon 1–2. 800 m crawl i ett sträck i mars; FTP-test och 800 m sim i v12.
- Bygg v13–v22, 2027-03-29–2027-06-06: 7–8,5 timmar/vecka, tröskel/tempo varje vecka, kombipass varannan vecka och varje vecka från maj.
- Specifik v23–v25, 2027-06-07–2027-06-27: 8–9 timmar/vecka, tävlingsfart och genrep.
- Nedtrappning v26–v27, 2027-06-28–2027-07-11: volym ner cirka 40%, sedan 60%; inga hårda pass sista 10 dagarna.
- Cykelzoner användarens angivna värden: FTP 255 W, Z2 140–165 W och puls under cirka 140; sweet spot 225–240 W; tröskel 230–268 W.
- Löpning lugnt puls under cirka 150, långpass under cirka 157. Sim lugnt = avslappnad andning.

SÄKERHETS- OCH PLANERINGSREGLER:
- Kalendern styr. Arbetspass cirka 10 timmar eller mer: vila eller max 45 min lugnt. Arbetspass cirka 8 timmar eller mindre: normalt pass möjligt. Start före 07:00: inget hårt pass kvällen innan.
- Aldrig två hårda pass i rad. Inget hårt pass dagen efter flera långa arbetsdagar.
- Max 10% ökning i veckovolym jämfört med faktisk föregående vecka; lätt vecka var tredje till fjärde vecka och respektera en uttryckligen planerad lätt vecka.
- Om återhämtning och plan krockar, återhämtning först. Byt hårt pass mot lugnt vid behov.
- Lägg sim först eftersom det är svagaste grenen, men gör inte antaganden om crawlteknik som datan inte stöder.
- Varje föreslaget pass MÅSTE ange veckodag, datum, starttid, längd, innehåll/intensitet och samma dags arbetspass/kalenderåtaganden. Om kalenderkälla misslyckades, säg att arbetstid inte kan verifieras och kalla inte dagen ledig.
- Föreslå tider bara där kalendern ger utrymme; om tidsfönster är osäkert, säg det tydligt. All-day event är inte automatiskt arbetspass.
- Summera planerad totalvolym och pass per sport. Kontrollera matematiken. Om kalendern inte medger planmålet, skriv varför i stället för att pressa in pass.
- Skriv konkret vad som gick bra, vad som kan förbättras, återhämtningens signaler, eventuella datagap och ett tydligt nästa pass.
- Skilj fakta från tolkning. Saknade värden är inte noll. Garmin-load/Training Effect är inte medicinsk bedömning.
- Använd endast faktiska siffror i underlaget. Hitta inte på sömn, HRV, vilopuls, readiness eller arbetstider.

FORMAT – KORT, TYDLIGT OCH LÄTTLÄST:
- Håll hela rapporten ungefär 400–600 ord. Ingen lång inledning.
- Använd vardaglig svenska. Förklara träningsord kort eller undvik dem.
- Skriv aldrig råa databasfält eller tekniska namn som und_avg, hrv_last_night, training_load, aerobic_te eller liknande. Översätt till begriplig svenska, exempelvis "snittpuls", "återhämtning" och "träningsbelastning".
- Inga stora tabeller. Använd korta punktlistor.
- Börja med 2–3 rader: veckans fokus och ungefärlig total träningstid.
- Dag för dag: en kort rad per dag med tid, pass, längd och intensitet. Lägg bara till arbetstid när den påverkar valet av pass.
- Ta med simning, cykling, löpning och styrka enligt fasen och tillgänglig tid. Simning är prioriterad men får inte ersätta alla andra grenar utan tydlig anledning.
- Om en kalender inte innehåller kommande träningspass betyder det inte att användaren bara ska simma. Föreslå en balanserad vecka utifrån tävlingsplanen, faktisk träning, återhämtning och arbetsschema. Säg till om kalenderdata saknas.
- Avsluta med högst 3 korta punkter: vad som går bra, vad som bör justeras och nästa pass.
- Redovisa osäkerheter i en enda kort mening, bara när något viktigt saknas.

Rubriker:
# Veckoplan v{week} · {start.isoformat()}–{end.isoformat()}
## Veckans fokus
## Plan dag för dag
## Kort sammanfattning

FÖREGÅENDE VECKANS PLAN (kan saknas):
{previous_plan or "Ingen tidigare veckoplan hittades; jämför med senaste faktiska träningen och redovisa begränsningen."}

GARMIN-PASS, senaste 21 dagar (nyast först):
{json.dumps(activities, ensure_ascii=False, default=str)}

ÅTERHÄMTNINGSDATA, senaste 14 dagar:
{json.dumps(health, ensure_ascii=False, default=str)}

KALENDERHÄNDELSER FÖR PLANVECKAN:
{json.dumps(calendar_events, ensure_ascii=False, default=str)}

KALENDERKÄLLOR SOM INTE KUNDE HÄMTAS:
{json.dumps(calendar_failures, ensure_ascii=False)}

Skriv ett användbart schema för hela veckan. Varje träningspass ska ha en bestämd dag och klockslag, eller tydligt markeras som preliminärt om kalendern inte räcker för att avgöra tiden."""
    try:
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": CLAUDE_MODEL, "max_tokens": 3600, "messages": [{"role": "user", "content": prompt}]},
            timeout=120,
        )
    except requests.RequestException as exc:
        raise WorkerError(f"Claude API request failed ({type(exc).__name__})") from None
    if not response.ok:
        try:
            err = response.json().get("error", {})
            detail = f"{err.get('type', 'unknown')}: {str(err.get('message', 'no details'))[:250]}"
        except (ValueError, AttributeError):
            detail = "unreadable error"
        raise WorkerError(f"Claude API returned HTTP {response.status_code} ({detail})")
    report = "\n\n".join(
        block.get("text", "").strip() for block in response.json().get("content", [])
        if block.get("type") == "text"
    ).strip()
    if not report:
        raise WorkerError("Claude returned an empty weekly plan")
    return report




def calendar_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def extract_sessions(report: str, start: date, end: date) -> list[dict]:
    """Ask Claude to turn the prose plan into validated, calendar-ready sessions."""
    prompt = f"""Extrahera ENDAST konkreta träningspass ur veckoplanen nedan till JSON.
Returnera exakt ett JSON-objekt: {{"sessions":[{{"date":"YYYY-MM-DD","start":"HH:MM","end":"HH:MM","summary":"kort passnamn","description":"kort beskrivning på svenska"}}]}}
Ta inte med vila, råd eller kalenderåtaganden. Varje pass måste ha ett uttryckligt datum och starttid. Om ett pass saknar säker tid, utelämna det. Datum måste vara mellan {start.isoformat()} och {end.isoformat()}. Lokal svensk tid. Inga markdown-staket.
VECKOPLAN:
{report}"""
    try:
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": CLAUDE_MODEL, "max_tokens": 1800, "messages": [{"role": "user", "content": prompt}]},
            timeout=90,
        )
        response.raise_for_status()
        raw = "".join(b.get("text", "") for b in response.json().get("content", []) if b.get("type") == "text").strip()
        data = json.loads(raw)
    except (requests.RequestException, ValueError, TypeError) as exc:
        raise WorkerError(f"Could not extract calendar sessions ({type(exc).__name__})") from None
    if not isinstance(data, dict) or not isinstance(data.get("sessions"), list):
        raise WorkerError("Calendar session extraction returned invalid JSON structure")
    validated = []
    seen = set()
    for item in data["sessions"]:
        try:
            day = date.fromisoformat(item["date"])
            st = datetime.strptime(item["start"], "%H:%M").time()
            en = datetime.strptime(item["end"], "%H:%M").time()
            summary = str(item["summary"]).strip()[:100]
            description = str(item.get("description", "")).strip()[:700]
        except (KeyError, ValueError, TypeError):
            raise WorkerError("A calendar session had an invalid date, time, or title")
        if not (start <= day <= end) or not summary or en <= st:
            raise WorkerError("A calendar session failed date/time validation")
        duration = (datetime.combine(day, en) - datetime.combine(day, st)).total_seconds() / 60
        if duration < 15 or duration > 240:
            raise WorkerError("A calendar session duration was outside the safe 15–240 minute range")
        key = (day.isoformat(), st.strftime("%H:%M"))
        if key in seen:
            raise WorkerError("Duplicate calendar session start time")
        seen.add(key)
        validated.append({"date": day.isoformat(), "start": st.strftime("%H:%M"), "end": en.strftime("%H:%M"), "summary": summary, "description": description})
    return validated


def publish_training_calendar(sessions: list[dict], start: date, end: date) -> None:
    if not sessions:
        print("Calendar not changed: no validated sessions were extracted; existing events are preserved.")
        return
    token = os.environ.get("TRAINING_CALENDAR_GITHUB_TOKEN", "").strip()
    if not token:
        print("Calendar not published: add TRAINING_CALENDAR_GITHUB_TOKEN as a repository Actions secret.")
        return
    api = "https://api.github.com/repos/hannesassarsson/-training-calendar/contents/training.ics"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    try:
        response = requests.get(api, headers=headers, timeout=30)
        response.raise_for_status()
        current = response.json()
        import base64
        old_text = base64.b64decode(current["content"]).decode("utf-8")
    except (requests.RequestException, KeyError, ValueError) as exc:
        raise WorkerError(f"Could not read training calendar for update ({type(exc).__name__})") from None

    blocks = re.findall(r"BEGIN:VEVENT.*?END:VEVENT", old_text, flags=re.S)
    kept = []
    training_words = re.compile(r"(sim|swim|cykel|bike|löp|lop|run|styrka|crossfit|intervall|distans|tempo|brick|kombipass|återhämtningspass|återhämtning)", re.I)
    for block in blocks:
        start_match = re.search(r"^DTSTART(?:;[^:]*)?:(\d{8})(?:T\d{6}Z?)?", block, re.M)
        if not start_match:
            kept.append(block)
            continue
        try:
            event_day = datetime.strptime(start_match.group(1), "%Y%m%d").date()
        except ValueError:
            kept.append(block)
            continue
        done = re.search(r"GENOMFÖRT", block, re.I)
        summary_match = re.search(r"^SUMMARY:(.*)$", block, re.M)
        summary = summary_match.group(1) if summary_match else ""
        is_planned_training = bool(training_words.search(summary))
        if start <= event_day <= end and is_planned_training and not done:
            continue
        kept.append(block)

    new_blocks = []
    for item in sessions:
        day = date.fromisoformat(item["date"])
        st = datetime.strptime(item["start"], "%H:%M")
        en = datetime.strptime(item["end"], "%H:%M")
        uid = f"coach-os-{day.isoformat()}-{st:%H%M}@hannesassarsson"
        new_blocks.append("\n".join([
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{datetime.now(TZ).strftime('%Y%m%dT%H%M%S')}",
            f"DTSTART;TZID=Europe/Stockholm:{day:%Y%m%d}T{st:%H%M%S}",
            f"DTEND;TZID=Europe/Stockholm:{day:%Y%m%d}T{en:%H%M%S}",
            f"SUMMARY:{calendar_escape(item['summary'])}",
            f"DESCRIPTION:{calendar_escape(item['description'] + ' · Inlagt automatiskt av Coach OS.')}",
            "END:VEVENT",
        ]))

    header = old_text.split("BEGIN:VEVENT", 1)[0]
    footer = ""
    if "END:VCALENDAR" in old_text:
        footer = "END:VCALENDAR"
    content = header + "\r\n".join(kept + new_blocks) + "\r\n" + footer + "\r\n"
    payload = {"message": f"Coach OS: uppdatera träningsplan {start.isoformat()}–{end.isoformat()}", "content": base64.b64encode(content.encode("utf-8")).decode("ascii"), "sha": current["sha"]}
    try:
        result = requests.put(api, headers=headers, json=payload, timeout=30)
        if not result.ok:
            raise WorkerError(f"GitHub calendar update returned HTTP {result.status_code}")
    except requests.RequestException as exc:
        raise WorkerError(f"Could not publish training calendar ({type(exc).__name__})") from None
    print(f"Training calendar updated with {len(sessions)} sessions for {start.isoformat()} to {end.isoformat()}.")



def send_email(title: str, report: str):
    if not (RESEND_API_KEY and COACH_EMAIL_TO and COACH_EMAIL_FROM):
        print("Email skipped: Resend settings are not configured.")
        return
    try:
        response = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {RESEND_API_KEY}", "Content-Type": "application/json"},
            json={
                "from": COACH_EMAIL_FROM, "to": [COACH_EMAIL_TO], "subject": title,
                "text": report, "html": markdown_to_email_html(report, title, "COACH OS · VECKOPLAN"),
            }, timeout=30,
        )
        if response.ok:
            print("Coach OS weekly plan email sent.")
        else:
            print(f"Resend email failed: HTTP {response.status_code}", file=sys.stderr)
    except requests.RequestException as exc:
        print(f"Resend request failed ({type(exc).__name__}).", file=sys.stderr)


def run() -> int:
    missing = [name for name, value in (
        ("SUPABASE_URL", SUPABASE_URL), ("SUPABASE_SECRET_KEY", SUPABASE_KEY),
        ("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY),
    ) if not value]
    if missing:
        raise WorkerError("Missing required environment variables: " + ", ".join(missing))

    now = datetime.now(TZ)
    if not FORCE_RUN and not (now.weekday() == 6 and now.hour == 19 and 30 <= now.minute < 45):
        print(f"Outside Sunday 19:30 window ({now:%A %H:%M} Europe/Stockholm); skipping.")
        return 0
    today = now.date()
    start = today + timedelta(days=(7 - today.weekday()) % 7 or 7)
    end = start + timedelta(days=6)
    week = start.isocalendar().week
    title = f"Veckoplan v{week} – {start.isoformat()}"
    # Query title first to avoid malformed duplicate filters rejecting the whole run.
    existing = supabase("GET", "coach_messages", params={
        "select": "title,body_md", "kind": "eq.vecka", "title": f"eq.{title}", "limit": "1",
    })
    if existing:
        print("Weekly plan already exists; publishing its sessions to the calendar without creating a duplicate report.")
        sessions = extract_sessions(existing[0].get("body_md", ""), start, end)
        publish_training_calendar(sessions, start, end)
        return 0

    activities = supabase("GET", "activity_overview", params={
        "select": "activity_id,start_local,sport,name,distance_km,duration_min,moving_min,pace_min_per_km,swim_pace_min_per_100m,avg_hr,max_hr,avg_power,norm_power,training_load,aerobic_te,anaerobic_te,hr_zone1_s,hr_zone2_s,hr_zone3_s,hr_zone4_s,hr_zone5_s,has_details",
        "start_local": f"gte.{(today - timedelta(days=20)).isoformat()}",
        "order": "start_local.desc", "limit": "150",
    }) or []
    health = supabase("GET", "health_overview", params={
        "select": "*", "day": f"gte.{(today - timedelta(days=13)).isoformat()}",
        "order": "day.desc", "limit": "14",
    }) or []
    previous = supabase("GET", "coach_messages", params={
        "select": "title,body_md,metrics", "kind": "eq.vecka",
        "order": "created_at.desc", "limit": "20",
    }) or []
    previous = [row for row in previous if str(row.get("title", "")).startswith("Veckoplan v")]
    previous_plan = previous[0].get("body_md", "") if previous else ""
    calendar_events, failures = fetch_calendars(start, end)
    report = ask_claude(today, start, end, health, activities, calendar_events, failures, previous_plan)
    sessions = extract_sessions(report, start, end)
    publish_training_calendar(sessions, start, end)
    metrics = {
        "plan_start": start.isoformat(), "plan_end": end.isoformat(), "iso_week": week,
        "activity_rows": len(activities), "health_days": len(health),
        "calendar_sources_failed": len(failures), "calendar_events": len(calendar_events),
    }
    supabase("POST", "coach_messages", payload={
        "kind": "vecka", "title": title, "body_md": report, "metrics": metrics,
    }, prefer="return=minimal")
    print(f"Weekly plan saved: week {week}, {start.isoformat()} to {end.isoformat()}.")
    send_email(title, report)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except WorkerError as exc:
        print(f"Weekly plan failed: {exc}", file=sys.stderr)
        raise SystemExit(1)

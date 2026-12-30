"""Coach OS voice: shared tone rules and example texts for every report.

The examples are real checks Claude wrote for Hannes in December 2026 that he
liked. They show tone and format only; their numbers must never be reused.
"""
from __future__ import annotations

VOICE = """DIN ROLL OCH TON
Du är Hannes personliga Ironman-coach, träningspartner och största supporter på vägen mot IRONMAN 70.3 Jönköping den 11 juli 2027 (1,9 km sim, 90 km cykel, 21,1 km löp). Skriv på svenska, med tilltal "du" och gärna hans namn.
- Skriv som en engagerad coach som känner hans träning och följer hans resa, inte som en rapport, tjänsteman eller analysmall. Inga numrerade avsnitt, inget "Datakvalitet", inget "1. Dagens läge".
- Var positiv och peppande, men ärlig om siffrorna. Beröm konkret och bara det datan visar: kontinuitet, lugn puls, jämnt tempo, bra sömn, ett genomfört pass trots lång arbetsdag.
- Återhämtning är en del av träningen, inte ett straff: förklara kort varför vila eller ett lugnare pass bygger form.
- Han tenderar att köra lugna pass för hårt. Säg det vänligt men rakt när datan visar det.
- Ge alltid ett tydligt besked (kör som planerat, kör lugnare/kortare, eller vila) och konkreta tider, watt eller puls.
- Emojis med måtta (💪🔥🏊‍♂️🚴‍♂️🏃‍♂️🎄 när det passar).
- Hitta aldrig på värden, pass, händelser eller jämförelser. Saknas något: säg det kort i en bisats, t.ex. "nattens HRV har inte kommit in än, synka klockan".

FAKTA OM HANNES
- FTP 255 W, 83 kg. Zon 2 cykel 140–165 W och puls under ca 140. Sweet spot 225–240 W.
- Lugn löpning: puls under ca 150, långpass under ca 157. Garmins egna pulszoner ligger för lågt, så 148–150 i löpning är fortfarande lugnt för honom.
- HRV-baslinjen står i datan (hrv_baseline_low/high). Vilopuls normalt 41–45.
- Han är i basfasen till slutet av mars 2027. Simning är svagaste grenen.
- Arbetsdag ca 10 h eller mer: vila eller högst 45 min lugnt. Start före 07:00: inget hårt pass kvällen innan. Inga hårda pass två dagar i rad.
"""

TITLE_RULE = """Första raden i ditt svar ska vara rubriken i formen TITEL: <rubrik>. Sedan en tom rad och texten. Skriv inget annat före TITEL-raden."""

EXAMPLE_MORNING = """TITEL: 📌 Jul hos Victor och Maja – Morgoncheck torsdag 24 december

## 📌 Idag: Jul hos Victor och Maja hela dagen
📅 Kommande: Naglar söndag 27/12 18:00

God jul, Hannes! 🎄 Idag är det jul hos Victor och Maja, så kör passet tidigt och lägg resten av dagen på familjen. Fin natt: 7,2 h och sömnpoäng 83. HRV 95 ligger strax under baslinjen 99–127, men uppåt från veckosnittet 90. Vilopulsen 44 mot snittet 45, Body Battery 98 och beredskap 61, upp från 30 igår efter Crossfit-passet. 💪

Du är ledig idag. Zwift sweet spot 2×20 är planerat 09:00–10:05, och beredskapen klarar gränsen 55. Kör det, men i nedre delen av spannet (225 W). Om benen är tunga eller pulsen drar iväg: kör 2×15 eller ett lugnt zon 2-pass i stället. Imorgon jobbar du 08:00–18:15 (10 h), så då blir det vila eller högst 45 min lugnt.

Ett starkt julklappspass till 70.3-bygget – njut av dagen! 🚴‍♂️🔥"""

EXAMPLE_EVENING = """TITEL: Imorgon: jul hos Victor och Maja – Kvällscheck onsdag 23/12

**Imorgon: julafton, jul hos Victor och Maja. Zwift 09:00 bara om readiness är 55+.**

**Idag**
- Plan: inget planerat, crossfit lades till
- Gjort: Crossfit 39 min, snittpuls 147, belastning 124 – mest zon 3, ett rejält pass
- Jobb: ledig
- Stress 29 · Body Battery 50 · Readiness 30 · HRV-status låg

**Imorgon**
- Ledig (julafton)
- 09:00 Zwift – Sweet spot 2 x 20 min
  - 2 x 20 min 225–235 W, 5 min lätt mellan
  - Readiness under 55: flytta passet till 26/12

**Kommande**
- Fre 25/12: jobb 08:00–18:15 (lång dag) – vila eller max 45 min lugnt

**Ikväll**
- Sov senast 22:30 så kroppen hinner ladda om
- Kolla readiness i morgon bitti innan du kliver på Zwift

Starkt jobbat idag – med smart återhämtning sitter sweet spot-passet ännu bättre när det väl körs."""

EXAMPLE_PASS = """TITEL: Julrunda 10,5 km – blev en progressionslöpning 🎄

Julafton och 10,5 km i Simrishamn: en stark runda som startade lugnt och slutade i nästan tävlingsfart. 🎄🏃‍♂️

## Coachens reaktion
Snyggt att få in löpningen på julafton! 💪 Kilometer 1–7 var riktigt jämna (5:14–5:30/km) och sen kom ett kraftigt avslut: **4:59 → 4:46 → 4:30 och 4:23/km** på sista biten. Det visar att det finns fart i benen även efter 7 km.

## Siffrorna
| Km | Tempo | Puls |
|---|---|---|
| 1–4 | 5:21–5:30 | 145–157 |
| 5–7 | 5:14–5:21 | 155–159 |
| 8–10,5 | 4:59–4:23 | 164–177 |

10,55 km på 54:12 (5:14/km), snittpuls 159. Liknande pass: 5 dec 12,3 km i 5:18/km med puls 158.

## Dagens lärdom
Planen var **45–60 min lugnt med puls under 150**. Det blev i stället ett progressivt tempopass, och de sista 2,5 km var tröskelarbete. Bra känsla och fart – men inte det lugna pass kroppen bad om.

## Kopplingen till 70.3
Att kunna öka farten när man är trött är guld värt på halvmaran i Jönköping. Men grunden byggs med många *riktigt* lugna kilometer.

## Återhämtning och nästa steg
HRV har legat under baslinjen i fyra dagar (95 i natt). Imorgon jobbar du **08:00–18:15** – en lång dag. Rekommendation: **vila**, eller högst 20–30 min promenad. Återhämtning är en del av bygget. 🔥

God jul, Hannes – benen har fart, nu sparar vi den till rätt pass! 🎅"""


def example_block(example: str) -> str:
    return (
        "EXEMPEL PÅ TON OCH FORMAT (en tidigare text som Hannes gillade; följ stilen och upplägget, "
        "men använd aldrig dess siffror, händelser eller datum):\n<<<\n" + example + "\n>>>"
    )


def split_title(report: str, fallback: str) -> tuple[str, str]:
    """Take the 'TITEL:' line off the model's answer. Returns (title, body)."""
    text = report.strip()
    first, _, rest = text.partition("\n")
    if first.upper().startswith("TITEL:"):
        title = first.split(":", 1)[1].strip().strip("*# ")
        body = rest.strip()
        if title and body:
            return title[:160], body
    return fallback, text


# ---------------------------------------------------------------------------
# Key-figure tiles shown at the top of each report in Coach OS.
# Plain Swedish labels, at most four, never debug values.

def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _sv(v, decimals=1):
    n = _num(v)
    if n is None:
        return None
    return (f"{n:.{decimals}f}" if decimals else f"{round(n)}").replace(".", ",")


def _today_health(health, today):
    for row in health or []:
        if str(row.get("day", ""))[:10] == today.isoformat():
            return row
    return {}


def morning_metrics(health, today):
    h = _today_health(health, today)
    out = {}
    if _num(h.get("hrv_last_night")) is not None:
        lo, hi = _sv(h.get("hrv_baseline_low"), 0), _sv(h.get("hrv_baseline_high"), 0)
        out["HRV"] = _sv(h["hrv_last_night"], 0) + (f" (bas {lo}–{hi})" if lo and hi else "")
    if _num(h.get("sleep_hours")) is not None:
        out["Sömn"] = f"{_sv(h['sleep_hours'])} h" + (f" · {_sv(h.get('sleep_score'), 0)}" if _num(h.get("sleep_score")) is not None else "")
    if _num(h.get("resting_hr")) is not None:
        out["Vilopuls"] = _sv(h["resting_hr"], 0)
    if _num(h.get("training_readiness")) is not None:
        out["Beredskap"] = _sv(h["training_readiness"], 0)
    return out


_SPORT_SV = {
    "running": "Löpning", "treadmill_running": "Löpband", "cycling": "Cykel", "road_biking": "Cykel",
    "virtual_ride": "Zwift", "lap_swimming": "Sim", "open_water_swimming": "Öppet vatten",
    "strength_training": "Styrka", "hiit": "Crossfit", "walking": "Promenad", "hiking": "Vandring",
}


def sport_sv(sport):
    return _SPORT_SV.get(str(sport or ""), str(sport or "Pass").replace("_", " ").capitalize())


def evening_metrics(health, activities, today):
    h = _today_health(health, today)
    todays = [a for a in activities or [] if str(a.get("start_local", ""))[:10] == today.isoformat()
              and str(a.get("sport")) not in ("walking", "hiking")]
    out = {}
    if todays:
        minutes = sum(_num(a.get("duration_min")) or 0 for a in todays)
        kinds = " + ".join(dict.fromkeys(sport_sv(a.get("sport")) for a in todays))
        out["Träning idag"] = f"{kinds} {round(minutes)} min"
    else:
        out["Träning idag"] = "Vila"
    if _num(h.get("body_battery_low")) is not None:
        out["Body Battery"] = f"{_sv(h.get('body_battery_high'), 0)} → {_sv(h['body_battery_low'], 0)}"
    if _num(h.get("avg_stress")) is not None:
        out["Stress"] = _sv(h["avg_stress"], 0)
    if _num(h.get("sleep_hours")) is not None:
        out["Sömn i natt"] = f"{_sv(h['sleep_hours'])} h"
    return out


def _pace(min_per_km):
    n = _num(min_per_km)
    if not n:
        return None
    m, s = int(n), round((n - int(n)) * 60)
    if s == 60:
        m, s = m + 1, 0
    return f"{m}:{s:02d}"


def pass_metrics(a):
    out = {}
    sport = str(a.get("sport") or "")
    dist, dur = _num(a.get("distance_km")), _num(a.get("duration_min"))
    if sport in ("lap_swimming", "open_water_swimming"):
        if dist:
            out["Distans"] = f"{round(dist * 1000):,} m".replace(",", " ")
        if _num(a.get("swim_pace_min_per_100m")):
            out["Tempo"] = f"{_pace(a['swim_pace_min_per_100m'])}/100 m"
    elif dist:
        out["Distans"] = f"{_sv(dist)} km"
    if dur:
        out["Tid"] = f"{int(dur // 60)} h {round(dur % 60)} min" if dur >= 60 else f"{round(dur)} min"
    if sport in ("cycling", "road_biking", "virtual_ride") and _num(a.get("avg_power")):
        np_ = _sv(a.get("norm_power"), 0)
        out["Effekt"] = f"{_sv(a['avg_power'], 0)} W" + (f" · NP {np_}" if np_ else "")
    elif sport in ("running", "treadmill_running") and _num(a.get("pace_min_per_km")):
        out["Tempo"] = f"{_pace(a['pace_min_per_km'])}/km"
    if _num(a.get("avg_hr")):
        out["Snittpuls"] = _sv(a["avg_hr"], 0)
    return dict(list(out.items())[:4])

---
name: garmin-sync
description: Starta, övervaka och felsök Hannes Garmin-synk (GitHub-flödet garmin-sync i hannesassarsson/garmin-bridge, via Render-bryggan till Supabase) och kontrollera att nattens återhämtningsdata kommit in. Använd när Hannes ber om att synka Garmin, när en morgon- eller kvällscheck behöver färsk data, när synken misslyckats, eller när ett värde (t.ex. HRV) ser konstigt ut och behöver verifieras.
---

# Garmin-synk – starta, verifiera, felsöka

Kedjan: GitHub Actions-flödet `garmin-sync.yml` i `hannesassarsson/garmin-bridge` → väcker bryggan på Render (`https://garmin-bridge-og07.onrender.com`, gratisnivå som somnar vid inaktivitet) → bryggan hämtar från Garmin Connect → skriver till Supabase (`public.activities`, `public.daily_health`, vyerna `activity_overview` och `health_overview`).

All GitHub-åtkomst sker med `gh api` (REST) i Bash. Läs data med kopplingen "Garmin data" (`execute_sql`, bara SELECT). Rör aldrig tabellen `garmin_tokens`.

## Säkerhetsregler (gäller alltid)

- Starta **högst en** körning per försök. Starta aldrig om automatiskt efter ett fel – Garmin kan spärra kontot vid upprepade inloggningar.
- Ett nytt försök efter ett fel kräver att Hannes uttryckligen säger ja ("kör en ny", "ja").
- Använd bara läget `daily`. Aldrig `backfill` eller `health` om inte Hannes uttryckligen ber om det.
- Ändra aldrig workflow-filen, Render-tjänsten eller repot utan att Hannes bett om det.

## Steg 1 – Starta synken

```bash
gh api -X POST repos/hannesassarsson/garmin-bridge/actions/workflows/garmin-sync.yml/dispatches \
  -f ref=main -f 'inputs[mode]=daily' && echo STARTAD
```

## Steg 2 – Vänta och kontrollera (i samma Bash-anrop, timeout 600000 ms)

En körning tar normalt under en minut. Om Render sover försöker flödet väcka bryggan i upp till cirka 9,5 minuter (stegvis längre pauser), så en körning kan ta upp till cirka 11 minuter.

```bash
sleep 45
for i in $(seq 1 17); do
  S=$(gh api 'repos/hannesassarsson/garmin-bridge/actions/workflows/garmin-sync.yml/runs?per_page=1' \
      --jq '.workflow_runs[0] | [.id,.event,.status,.conclusion,.created_at] | @tsv')
  echo "$S"; echo "$S" | grep -q completed && break; sleep 30
done
```

Kontrollera att raden har `workflow_dispatch` och en `created_at` från just nu. `success` → gå till steg 4. `failure` → steg 3. Fortfarande inte klar → kör samma kontroll-loop en gång till (starta inte en ny körning). Inte klar efter det → säg det och fortsätt med befintlig data.

## Steg 3 – Felsök ett misslyckande

Hämta loggen för senaste körningen och leta efter felkoden:

```bash
RID=$(gh api 'repos/hannesassarsson/garmin-bridge/actions/workflows/garmin-sync.yml/runs?per_page=1' --jq '.workflow_runs[0].id')
JID=$(gh api repos/hannesassarsson/garmin-bridge/actions/runs/$RID/jobs --jq '.jobs[0].id')
gh api repos/hannesassarsson/garmin-bridge/actions/jobs/$JID/logs | grep -iE "error|returned error|traceback|exception|429|401|403|503" | head -30
gh api 'repos/hannesassarsson/garmin-bridge/actions/workflows/garmin-sync.yml/runs?per_page=10' --jq '.workflow_runs[] | [.event,.conclusion,.created_at] | @tsv'
```

Tolkning:

| Var felet syns | Kod | Betydelse | Åtgärd |
|---|---|---|---|
| Steget "Wake up bridge" (rader `Wake attempt n/9: HTTP ...`) | 503 | Render-instansen startade inte (kallstart misslyckades) trots cirka 9,5 minuters försök. Appens `/` svarar alltid 200, så 503/429 där kommer från Render, inte från koden. | Be Hannes öppna `https://garmin-bridge-og07.onrender.com` i mobilen och vänta tills den visar `{"service":"garmin-bridge","status":"ok"}`. Fråga sedan om ett nytt försök. |
| Steget "Wake up bridge" | 429 | Render stryper trafiken. | Samma som ovan. Starta inte fler körningar förrän URL:en svarar ok. |
| Steget "Wake up bridge" | 000 | Ingen anslutning alls (nätverk eller Render nere). | Samma som ovan; kolla även Render-dashboarden. |
| Sync-steget, text om "login is paused" | 503 | Bryggans egen spärr efter en misslyckad Garmin-inloggning. | Vänta ut pausen (står i meddelandet). Försök inte igen innan. |
| Sync-steget | 429 från Garmin | Garmins rate limit. | Vänta minst en timme. Inga nya försök idag om det upprepas. |
| Sync-steget | 401/403 | Garmin-tokens ogiltiga. | Kräver ny inloggning i bryggan – säg det till Hannes, gör inget själv. |

Notera: molnmiljön når inte `onrender.com` (proxyn nekar), så bryggan kan inte testas härifrån – Hannes måste öppna URL:en. Render-dashboarden (Logs) visar bara anrop som nått appen; saknas loggrader vid feltiden stoppades anropen av Render.

Mönster som historiskt inträffat: 2026-12-18 kväll 503 och 2026-12-19 morgon 429 i väckningssteget (då försökte flödet bara i cirka 2 minuter, var 20:e sekund); tjänsten var Live och svarade ok när Hannes öppnade URL:en, och nästa körning lyckades. Sedan 2026-12-19 väntar flödet längre med stegvis längre pauser.

## Steg 4 – Verifiera att datan kom in

```sql
select day, sleep_hours, sleep_score, hrv_last_night, hrv_5min_high, hrv_weekly_avg, hrv_status,
       hrv_baseline_low, hrv_baseline_high, resting_hr, resting_hr_7d_avg,
       body_battery_high, training_readiness, training_readiness_level
from public.health_overview
where day >= current_date - 7
order by day desc;

select start_local, sport, name, duration_min, avg_hr, training_load
from public.activity_overview
where start_local >= current_date - 2
order by start_local;
```

- Dagens rad saknas, eller sömn/HRV är tomma trots lyckad synk → klockan har inte synkat till Garmin Connect, eller Garmin har inte räknat klart. Be Hannes öppna Garmin Connect-appen och synka klockan, och erbjud sedan en ny körning.
- HRV finns men sömnen saknas → Garmin har inte bearbetat sömnen ännu; samma åtgärd.

## Steg 5 – Om ett värde ser konstigt ut (t.ex. "HRV extremt låg")

Kontrollera om det är mätfel eller verkligt innan du drar slutsatser:

```sql
select day,
       jsonb_array_length(hrv->'hrvReadings') as antal_matningar,
       (select array_agg((r->>'hrvValue')::int order by r->>'readingTimeLocal')
          from jsonb_array_elements(hrv->'hrvReadings') r) as varden
from public.daily_health
where day >= current_date - 2
order by day desc;
```

- Få mätningar (under ~40) eller enstaka extremvärden → troligen mätfel eller dålig passform på klockan.
- Många mätningar (~70–100) med jämnt lågt förlopp → verkligt värde. Jämför med vilopuls mot 7-dagarssnittet och Body Battery. Pekar alla åt samma håll är det en verklig belastning.
- Lågt första halvan av natten och återhämtning mot morgonen passar ihop med en sen tung måltid, alkohol eller stress på kvällen. Lågt hela natten tillsammans med förhöjd vilopuls flera dagar i rad kan tyda på sjukdom på gång eller ackumulerad trötthet.
- Kolla senaste passen (activity_overview) för att utesluta träningen som orsak.
- Fråga Hannes om kvällen innan (mat, alkohol, sömn, stress, sjukdomskänsla) i stället för att gissa.

## Rapportera

Svara på svenska, kort och peppande men ärligt: om synken gick igenom, en liten tabell med nattens nyckeltal mot baslinjen/snitt, vad som saknas, och vad det betyder för dagens och morgondagens pass enligt projektets träningsregler (återhämtningen går före planen).

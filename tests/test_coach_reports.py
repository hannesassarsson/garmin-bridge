"""Offline tests for Coach OS calendar parsing and historical baseline aggregation."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from morning_check import parse_ics  # noqa: E402
from historical_baseline import build_baseline  # noqa: E402


def test_parse_ics_formats_timed_events_and_all_day_events():
    source = """BEGIN:VCALENDAR
BEGIN:VEVENT
SUMMARY:Arbetspass
DTSTART;TZID=Europe/Stockholm:20261227T093000
DTEND;TZID=Europe/Stockholm:20261227T180000
END:VEVENT
BEGIN:VEVENT
SUMMARY:Ledig dag
DTSTART;VALUE=DATE:20261228
DTEND;VALUE=DATE:20261229
END:VEVENT
END:VCALENDAR
"""
    events = parse_ics(source, "Arbetsschema", date(2026, 12, 27))

    assert len(events) == 2
    assert events[0]["summary"] == "Arbetspass"
    assert events[0]["start"] == "09:30"
    assert events[0]["end"] == "18:00"
    assert events[0]["all_day"] is False
    assert events[1]["summary"] == "Ledig dag"
    assert events[1]["start"] == "heldag"
    assert events[1]["all_day"] is True


def test_parse_ics_unfolds_continued_summary():
    source = """BEGIN:VCALENDAR
BEGIN:VEVENT
SUMMARY:Träning med ett
 långt namn
DTSTART:20261227T070000
DTEND:20261227T080000
END:VEVENT
END:VCALENDAR
"""
    events = parse_ics(source, "Träning", date(2026, 12, 27))
    assert events[0]["summary"] == "Träning med ettlångt namn"
    assert events[0]["start"] == "07:00"


def test_baseline_aggregates_sessions_by_sport_without_filling_missing_metrics():
    rows = [
        {
            "activity_id": 1, "start_local": "2026-10-01T08:00:00+02:00",
            "sport": "running", "distance_km": 10, "duration_min": 55,
            "pace_min_per_km": 5.5, "avg_hr": 150, "training_load": 90,
            "has_details": True,
        },
        {
            "activity_id": 2, "start_local": "2026-10-05T08:00:00+02:00",
            "sport": "running", "distance_km": 8, "duration_min": 48,
            "pace_min_per_km": 6, "avg_hr": 145, "training_load": None,
            "has_details": False,
        },
        {
            "activity_id": 3, "start_local": "2026-10-06T08:00:00+02:00",
            "sport": "cycling", "distance_km": 30, "duration_min": 65,
            "avg_hr": None, "training_load": 80, "has_details": True,
        },
    ]

    baseline = build_baseline(rows, "2026-09-01", "2026-12-27")

    assert baseline["total_sessions"] == 3
    assert baseline["sessions_with_details"] == 2
    running = baseline["by_sport"]["running"]
    assert running["sessions"] == 2
    assert running["total_distance_km"] == 18
    assert running["total_duration_min"] == 103
    assert running["median_run_pace_min_per_km"] == 5.75
    assert running["median_avg_hr_bpm"] == 147.5
    assert running["total_reported_training_load"] == 90
    cycling = baseline["by_sport"]["cycling"]
    assert cycling["median_avg_hr_bpm"] is None
    assert cycling["sessions_with_details"] == 1
    assert baseline["by_month_and_sport"]["2026-10 | running"]["sessions"] == 2


class FixedDateTime:
    """Deterministic local clock for schedule-window tests."""

    @classmethod
    def now(cls, tz=None):
        from datetime import datetime
        return datetime(2026, 12, 27, cls.hour, 35, tzinfo=tz)


def _mock_report_run(monkeypatch, module, hour, expected_kind):
    from datetime import datetime as RealDateTime

    class Clock:
        @classmethod
        def now(cls, tz=None):
            return RealDateTime(2026, 12, 27, hour, 35, tzinfo=tz)

    monkeypatch.setattr(module, "datetime", Clock)
    monkeypatch.setattr(module, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(module, "SUPABASE_KEY", "test-secret")
    monkeypatch.setattr(module, "ANTHROPIC_API_KEY", "test-anthropic")
    monkeypatch.setattr(module, "FORCE_RUN", False)
    saved = []
    sent = []

    def fake_supabase(method, table, *, params=None, payload=None, prefer=None):
        if method == "GET" and table == "coach_messages":
            return []
        if method == "GET":
            return []
        if method == "POST" and table == "coach_messages":
            saved.append(payload)
            return None
        raise AssertionError((method, table))

    monkeypatch.setattr(module, "supabase", fake_supabase)
    monkeypatch.setattr(module, "fetch_calendars", lambda today: ([], []))
    ask_name = "ask_evening" if expected_kind == "kvall" else "ask_claude"
    monkeypatch.setattr(module, ask_name, lambda *args: "Test rapport")
    monkeypatch.setattr(module, "send_email", lambda title, report: sent.append((title, report)))

    assert module.run() == 0
    assert len(saved) == 1
    assert saved[0]["kind"] == expected_kind
    assert saved[0]["metrics"]["manual_test"] is False
    assert len(sent) == 1


def test_morning_report_run_saves_supported_kind(monkeypatch):
    import morning_check

    _mock_report_run(monkeypatch, morning_check, 8, "morgon")


def test_evening_report_run_saves_supported_kind(monkeypatch):
    import evening_check

    _mock_report_run(monkeypatch, evening_check, 20, "kvall")


def test_email_renderer_converts_markdown_tables_and_headings():
    from email_formatting import markdown_to_email_html

    report = """## Löpning per sport

| Månad | Pass | Avstånd (km) |
|---|---:|---:|
| Sep | 16 | 117.2 |
| Okt | 12 | 70.9 |

**Trend:** Volym stabil.
- Fortsätt lugnt
- Prioritera återhämtning
"""
    rendered = markdown_to_email_html(report, "Historisk baslinje")

    assert "<h2" in rendered
    assert "<table" in rendered
    assert "<th" in rendered
    assert "<td" in rendered
    assert "<strong>Trend:</strong>" in rendered
    assert "<li" in rendered
    assert "| Månad |" not in rendered
    assert "---" not in rendered



def test_weekly_calendar_parser_keeps_events_for_entire_requested_week():
    from weekly_plan import parse_calendar_week

    source = """BEGIN:VCALENDAR
BEGIN:VEVENT
SUMMARY:Arbetspass
DTSTART;TZID=Europe/Stockholm:20261229T070000
DTEND;TZID=Europe/Stockholm:20261229T180000
END:VEVENT
BEGIN:VEVENT
SUMMARY:Simning
DTSTART:20270102T090000
DTEND:20270102T100000
END:VEVENT
BEGIN:VEVENT
SUMMARY:Utanför perioden
DTSTART:20270104T090000
DTEND:20270104T100000
END:VEVENT
END:VCALENDAR
"""
    events = parse_calendar_week(
        source, "Kalender", date(2026, 12, 28), date(2027, 1, 3)
    )

    assert len(events) == 2
    assert events[0]["date"] == "2026-12-29"
    assert events[0]["start"] == "07:00"
    assert events[0]["end"] == "18:00"
    assert events[1]["date"] == "2027-01-02"
    assert events[1]["start"] == "09:00"

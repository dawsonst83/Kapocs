"""Naptár: Google-stílusú iCal feldolgozása (időzóna, egész napos, ismétlődő, kihagyott, áthelyezett)."""
from datetime import date, datetime

ICS = """BEGIN:VCALENDAR
PRODID:-//Google Inc//Google Calendar 70.9054//EN
VERSION:2.0
BEGIN:VEVENT
DTSTART;TZID=Europe/Budapest:20261210T180000
DTEND;TZID=Europe/Budapest:20261210T190000
SUMMARY:Fogorvos\\, Dr. Kiss
LOCATION:Sopron\\, Fő tér 1.
UID:a1@google.com
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20261224
DTEND;VALUE=DATE:20261225
SUMMARY:Szenteste
UID:a2@google.com
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:19900315
RRULE:FREQ=YEARLY
SUMMARY:Anya születésnapja
UID:a3@google.com
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=Europe/Budapest:20261201T090000
RRULE:FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20261231T225959Z
EXDATE;TZID=Europe/Budapest:20261210T090000
SUMMARY:Edzés
UID:a4@google.com
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=Europe/Budapest:20261217T110000
RECURRENCE-ID;TZID=Europe/Budapest:20261217T090000
SUMMARY:Edzés (később)
UID:a4@google.com
END:VEVENT
BEGIN:VEVENT
DTSTART:20261209T100000Z
SUMMARY:Lemondva
STATUS:CANCELLED
UID:a5@google.com
END:VEVENT
END:VCALENDAR
"""


def test_google_ical(app):
    from kapocs.naptar import parse_ics, ev_date
    ev = parse_ics(ICS, today=date(2026, 12, 8))
    by = {}
    for e in ev:
        by.setdefault(e["title"], []).append(e)
    assert by["Fogorvos, Dr. Kiss"][0]["where"] == "Sopron, Fő tér 1."
    assert by["Szenteste"][0]["allday"] and by["Szenteste"][0]["start"] == date(2026, 12, 24)
    assert [ev_date(e) for e in by["Anya születésnapja"]] == [date(2027, 3, 15)]
    edzes = sorted(ev_date(e) for e in by["Edzés"])
    assert date(2026, 12, 10) not in edzes                       # kihagyott alkalom
    assert date(2026, 12, 17) not in edzes                       # áthelyezett alkalom
    assert date(2026, 12, 15) in edzes and date(2026, 12, 31) in edzes
    assert by["Edzés (később)"][0]["start"].hour in (10, 11)     # helyi idő (CI-n UTC is lehet)
    assert "Lemondva" not in by


def test_helyi_emlekeztetok(app):
    from kapocs.common import QSettings
    from kapocs.naptar import local_reminders, save_local_reminders
    st = QSettings("kapocs-teszt-naptar", "x")
    save_local_reminders(st, [dict(start=datetime(2026, 12, 9, 8, 30), allday=False, title="Gyógyszer", id="1"),
                              dict(start=date(2026, 12, 31), allday=True, title="Szilveszter", id="2")])
    got = sorted(local_reminders(st), key=lambda e: e["title"])
    assert got[0]["title"] == "Gyógyszer" and got[0]["start"] == datetime(2026, 12, 9, 8, 30)
    assert got[1]["allday"] and got[1]["src"] == "local"

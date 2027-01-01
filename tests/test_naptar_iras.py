"""Írás a Google Naptárba: a valódi szkript fut Node-ban, egy utánzott Google Naptár fölött."""
import json
import os
import shutil
import socket
import select
import stat
import subprocess
import time
from datetime import date, datetime, timedelta

import pytest

# A Google-hoz hasonlóan a válasz nem a kérésre jön, hanem egy átirányított GET-re.
SERVER = r"""
const fs = require('fs'), http = require('http'), vm = require('vm');
let evs = [], n = 0, cache = {}, out = {}, drop = false;
const mid = d => new Date(d.getFullYear(), d.getMonth(), d.getDate());
class Ev {
  constructor(t, s, e, a, o) { this.id = (++n) + '@google.com'; this.t = t; this.s = s; this.e = e; this.a = a;
    this.l = (o || {}).location || ''; this.d = (o || {}).description || ''; this.own = true;
    this.em = []; this.po = [10]; }
  getEmailReminders() { return this.em.slice(); } getPopupReminders() { return this.po.slice(); }
  removeAllReminders() { this.em = []; this.po = []; }
  addEmailReminder(m) { this.chk(m); this.em.push(m); } addPopupReminder(m) { this.chk(m); this.po.push(m); }
  chk(m) { if (!(m >= 5 && m <= 40320)) throw new Error('A reminder has an illegal time.'); }
  getId() { return this.id; } getTitle() { return this.t; } setTitle(t) { this.t = t; }
  getLocation() { return this.l; } setLocation(t) { this.l = t; }
  getDescription() { return this.d; } setDescription(t) { this.d = t; }
  isAllDayEvent() { return this.a; } isRecurringEvent() { return !!this.r; } isOwnedByMe() { return this.own; }
  getStartTime() { return this.s; } getEndTime() { return this.e; }
  getAllDayStartDate() { return this.s; } getAllDayEndDate() { return this.e; }
  setTime(s, e) { if (!(s < e)) throw new Error('Event start time must be before event end time.');
    this.s = s; this.e = e; this.a = false; }
  setAllDayDates(s, e) { this.s = mid(s); this.e = mid(e); this.a = true; }
  deleteEvent() { evs = evs.filter(x => x !== this); }
}
const cal = {
  getId: () => 'en@example.com', getName: () => 'Saját',
  getEvents: (a, b) => evs.filter(x => x.s < b && x.e > a),
  getEventById: i => evs.find(x => x.id === i) || null,
  createEvent: (t, s, e, o) => { const x = new Ev(t, s, e, false, o); evs.push(x); return x; },
  createAllDayEvent: (t, s, e, o) => { const x = new Ev(t, s, e, true, o); evs.push(x); return x; },
};
const ctx = {
  CalendarApp: {getDefaultCalendar: () => cal},
  CacheService: {getScriptCache: () => ({get: k => cache[k] || null, put: (k, v) => { cache[k] = v; }})},
  LockService: {getScriptLock: () => ({waitLock() {}, releaseLock() {}})},
  ContentService: {MimeType: {JSON: 1}, createTextOutput: t => ({t, setMimeType() { return this; }})}, Date,
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx);
http.createServer((q, r) => {
  if (q.method === 'GET') {
    if (q.url === '/drop') { drop = true; return r.end('ok'); }
    if (q.url === '/weekly') {                           // két alkalom, közös azonosítóval
      const b = new Date(); b.setHours(8, 0, 0, 0);
      for (const k of [1, 8]) { const s = new Date(b); s.setDate(s.getDate() + k);
        const x = new Ev('Edzés', s, new Date(+s + 36e5), false); x.id = 'heti@google.com'; x.r = 1; evs.push(x); }
      return r.end('ok');
    }
    if (q.url === '/emlek') return r.end(JSON.stringify(evs.map(x => [x.em, x.po])));
    if (q.url === '/login') return r.end('<html>Bejelentkezés</html>');
    return r.end(out[q.url] || '');
  }
  let body = ''; q.setEncoding('utf8'); q.on('data', d => body += d);
  q.on('end', () => {
    if (q.url === '/login') { r.writeHead(302, {Location: '/login'}); return r.end(); }
    const k = '/valasz' + Math.random(); out[k] = ctx.doPost({postData: {contents: body}}).t;
    if (drop) { drop = false; return q.socket.destroy(); }
    r.writeHead(302, {Location: k}); r.end();
  });
}).listen(0, '127.0.0.1', function () { console.log(this.address().port); });
"""


@pytest.fixture
def local_server_allowed():
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
    except PermissionError:
        pytest.skip("A környezet nem engedélyezi a helyi HTTP-tesztkiszolgálót.")


@pytest.fixture
def google(app, tmp_path, monkeypatch, local_server_allowed):
    node = shutil.which("node")
    if not node:
        pytest.skip("nincs node")
    from kapocs import naptar_iras as ni
    monkeypatch.setattr(ni, "LINK_FILE", str(tmp_path / "naptar-iras.json"))
    (tmp_path / "szkript.js").write_text(ni.script_text(ni.link_key()), encoding="utf-8")
    (tmp_path / "server.js").write_text(SERVER, encoding="utf-8")
    p = subprocess.Popen([node, str(tmp_path / "server.js"), str(tmp_path / "szkript.js")],
                         stdout=subprocess.PIPE, text=True)
    try:
        if not select.select([p.stdout], [], [], 10)[0]:
            pytest.fail("A helyi naptárteszt kiszolgálója nem indult el időben.")
        port = p.stdout.readline().strip()
        if not port.isdecimal() or not 0 < int(port) < 65536:
            pytest.fail("A helyi naptárteszt kiszolgálója nem adott érvényes portot.")
        base = f"http://127.0.0.1:{port}"
        ni.save_link(dict(ni.load_link(), url=base + "/exec", calendar="en@example.com"))
        yield ni, base
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()
        p.stdout.close()


def _get(url):
    import urllib.request
    return urllib.request.urlopen(url, timeout=10).read()


def _wait(app, cond, secs=10):
    end = time.time() + secs
    while not cond() and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    assert cond()


def _send(app, ni, what, event=None, old=None):
    got = []
    w = ni.CalendarWriter()
    w.done.connect(lambda *a: got.append(a))
    w.send(what, event, old)
    _wait(app, lambda: got)
    return got[0][3], got[0][4]


def _event(**kw):
    d = datetime.now().replace(hour=14, minute=30, second=0, microsecond=0) + timedelta(days=3)
    return dict(dict(start=d, end=(d + timedelta(minutes=45)).isoformat(), allday=False, title="Fogorvos: őű „€”",
                     where="Sopron", desc="két\nsor", id="keres1", src="google"), **kw)


def _list(ni):
    return ni.list_events(ni.load_link(), date.today() - timedelta(days=40), date.today() + timedelta(days=120))


def test_felvetel_modositas_torles(app, google):
    ni, _ = google
    ev = _event()
    new, err = _send(app, ni, "uj", ev)
    assert not err and new["uid"] and new["own"]
    assert {k: new[k] for k in ("start", "end", "title", "where", "desc")} == \
        {k: ev[k] for k in ("start", "end", "title", "where", "desc")}
    assert _list(ni) == ("en@example.com", [new])
    # időpontosból háromnapos egész napos lesz
    d = date.today() + timedelta(days=5)
    changed, err = _send(app, ni, "modosit", dict(new, title="Szabadság", allday=True, start=d,
                                                  end=(d + timedelta(days=2)).isoformat()), new)
    assert not err and changed["allday"] and changed["start"] == d
    assert changed["end"] == (d + timedelta(days=2)).isoformat() and changed["uid"] == new["uid"]
    # a régi időponttal már nem található
    assert "már nincs" in _send(app, ni, "torol", None, new)[1]
    assert _send(app, ni, "torol", None, changed)[1] == "" and _list(ni)[1] == []


def test_elveszett_valasz_utan_nincs_ket_esemeny(app, google):
    ni, base = google
    _get(base + "/drop")
    assert _send(app, ni, "uj", _event())[1]
    new, err = _send(app, ni, "uj", _event(title="Javított cím"))
    assert not err and [e["title"] for e in _list(ni)[1]] == ["Javított cím"] and new["title"] == "Javított cím"


def test_ismetlodobol_csak_egy_alkalom(app, google):
    ni, base = google
    _get(base + "/weekly")
    first, second = sorted(_list(ni)[1], key=lambda e: e["start"])
    assert first["uid"] == second["uid"] and first["rec"]
    assert not _send(app, ni, "torol", None, second)[1]
    assert _list(ni)[1] == [first]


def test_hibak_erthetoek_es_a_kulcs_nem_latszik(app, google):
    ni, base = google
    link = ni.load_link()
    with pytest.raises(ValueError, match="más kulcs"):
        ni.call(dict(link, key="rossz"), "lista", tol=0, ig=1)
    with pytest.raises(ValueError, match="Bárki"):
        ni.call(dict(link, url=base + "/login"), "proba")
    with pytest.raises(ValueError) as e:
        ni.call(dict(link, url="http://127.0.0.1:1/exec"), "proba")
    assert link["key"] not in str(e.value)
    assert stat.S_IMODE(os.stat(ni.LINK_FILE).st_mode) == 0o600


def test_emailes_emlekezteto(app, google):
    ni, base = google
    reminders = lambda: json.loads(_get(base + "/emlek"))
    new, err = _send(app, ni, "uj", _event(mail=[1440]))
    assert not err and new["mail"] == [1440] and reminders() == [[[1440], [10]]]
    assert ni.load_link()["version"] == ni.SCRIPT_VERSION                  # legközelebb nem kérdezi meg újra
    same, err = _send(app, ni, "modosit", dict(new, title="Más cím"), new)
    assert not err and same["mail"] == [1440] and reminders() == [[[1440], [10]]]
    off, err = _send(app, ni, "modosit", dict(same, mail=[]), same)        # a telefonos értesítés megmarad
    assert not err and off["mail"] == [] and reminders() == [[[], [10]]]


def test_regi_szkriptnel_szol_es_nem_ment_email_nelkul(app, google, monkeypatch):
    ni, base = google
    real, sent = ni.call, []

    def old_script(link, what, **kw):
        sent.append(what)
        answer = real(link, what, **kw)
        return dict(answer, valtozat=1) if what == "proba" else answer
    monkeypatch.setattr(ni, "call", old_script)
    new, err = _send(app, ni, "uj", _event(mail=[60]))
    assert new is None and "frissíteni" in err and sent == ["proba"]
    assert not _send(app, ni, "uj", _event())[1] and sent == ["proba", "uj"]
    dlg = ni.CalendarLinkDialog()
    assert not dlg.update_hint.isHidden()
    dlg._checked(ni.load_link(), {"naptar": "en@example.com", "valtozat": 2}, "")
    assert dlg.update_hint.isHidden()


def test_ablak_email_valaszto(app):
    from kapocs.kezdolap_naptar import ReminderDialog
    assert ReminderDialog(date(2026, 12, 20)).mail.isHidden()             # csak a Google tud levelet küldeni
    d = ReminderDialog(date(2026, 12, 20), google=True)
    d.title.setText("Orvos")
    assert not d.mail.isHidden() and d.event_data()["mail"] == []
    d.mail.setCurrentIndex(d.mail.findData(1440))
    assert d.event_data()["mail"] == [1440]
    d.allday.setChecked(True)                                             # éjfél előtt 900 perc: előző nap 9:00
    assert d.event_data()["mail"] == [900]
    d.target.setCurrentIndex(d.target.findData("local"))
    assert d.mail.isHidden() and "mail" not in d.event_data()
    e = ReminderDialog(date(2026, 12, 20), google=True, edit=True, event=_event(mail=[45, 1440]))
    assert e.mail.currentData() == 45 and e.event_data()["mail"] == [45, 1440]
    e.mail.setCurrentIndex(0)
    assert e.event_data()["mail"] == []


def test_cim_ellenorzese():
    from kapocs.naptar_iras import clean_url
    ok = "https://script.google.com/macros/s/AKfy_c-b1/exec"
    assert clean_url(f"  {ok}?x=1 ") == ok
    assert clean_url("https://script.google.com/a/macros/ceg.hu/s/AK1/exec")
    for bad in ("", "https://script.google.com/macros/s/AK1/dev", "https://gonosz.hu/macros/s/AK1/exec",
                "http://script.google.com/macros/s/AK1/exec", "https://script.google.com/home/projects/1/edit"):
        with pytest.raises(ValueError):
            clean_url(bad)


def test_letoltes_nem_duplaz_es_hibanal_megtartja(app, google):
    ni, base = google
    from kapocs.common import QSettings
    from kapocs.naptar import CalendarFetcher
    _send(app, ni, "uj", _event())
    st = QSettings("kapocs-teszt-naptar-iras", "x")
    # a saját naptár iCal-címe: le sem tölti (ez a cím nem is létezik)
    st.setValue("cal/ics", "http://127.0.0.1:1/calendar/ical/en%40example.com/private-1/basic.ics")
    st.setValue("cal/cache", "[]")
    f, got = CalendarFetcher(st), []
    f.done.connect(lambda ev, err: got.append((ev, err)))
    f.fetch()
    f.fetch()
    assert f.again
    _wait(app, lambda: got)
    assert len(got[0][0]) == 1 and got[0][1] == "" and f.cached() == got[0][0]
    ni.save_link(dict(ni.load_link(), url="http://127.0.0.1:1/exec"))
    f.fetch()
    _wait(app, lambda: len(got) > 1)
    assert got[1][0] == got[0][0] and f.script_err


def test_ablak_adatai(app):
    from PyQt6.QtCore import QDate, QTime
    from kapocs.kezdolap_naptar import ReminderDialog
    local = ReminderDialog(date(2026, 12, 20))
    local.title.setText("Gyógyszer")
    assert local.event_data()["src"] == "local" and local.event_data()["start"] == datetime(2026, 12, 20, 9)
    assert local.where.isHidden() and local.target.isHidden()
    d = ReminderDialog(date(2026, 12, 31), google=True)
    d.title.setText("Szilveszter")
    d.time.setTime(QTime(23, 30))                         # az egyórás hossz átnyúlik az új évbe
    assert d.event_data()["end"] == "2027-01-01T00:30:00" and not d.where.isHidden()
    d.end_date.setDate(QDate(2026, 12, 30))
    d._save()
    assert d.result() == 0 and "vége" in d.error.text()
    d.date.setDate(QDate(2026, 12, 24))
    d.end_date.setDate(QDate(2026, 12, 26))
    d.allday.setChecked(True)
    assert d.event_data()["end"] == "2026-12-26" and d.end_time.isHidden()
    again = ReminderDialog(date(2026, 1, 1), google=True, event=d.event_data(), error="hiba")
    assert again.event_data() == d.event_data() and not again.error.isHidden()


def test_kezdolap_felveszi_es_torli(app, google, shared_ctrl, monkeypatch):
    ni, _ = google
    home = shared_ctrl.window.home_page
    before = home.cal_events
    home.cal_events = []
    try:
        home._cal_send("uj", _event())
        assert "Mentés" in home.cal_status.text()
        _wait(app, lambda: home.cal_events and not home.cal_writer.busy and not home.cal_fetcher.busy)
        assert [e["title"] for e in home.cal_events] == [_event()["title"]]
        retry = []
        monkeypatch.setattr(home, "add_reminder", lambda *a: retry.append(a))
        key = ni.load_link()
        ni.save_link(dict(key, key="rossz"))
        home._cal_send("uj", _event(id="keres2"))
        _wait(app, lambda: retry)
        assert retry[0][1]["title"] == _event()["title"] and "kulcs" in retry[0][2]
        ni.save_link(key)
        home._cal_send("torol", None, home.cal_events[0])
        _wait(app, lambda: not home.cal_events and not home.cal_writer.busy)
    finally:
        _wait(app, lambda: not home.cal_fetcher.busy)
        app.processEvents()
        home.cal_events = before


def test_kulcs_kimarad_a_beallitasok_mentesebol(app, google, shared_ctrl, tmp_path):
    ni, _ = google
    from kapocs.beallitasok import export_settings
    path = str(tmp_path / "ment.json")
    export_settings(shared_ctrl.settings, path)
    text = json.dumps(json.load(open(path, encoding="utf-8")))
    assert ni.load_link()["key"] not in text


def test_mentes_megszakadt_valasznal(app, monkeypatch, local_server_allowed):
    """A kiszolgáló fogadja a kérést, de nem küldi végig a darabolt választ."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread
    from kapocs import naptar_iras as ni

    class Broken(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(b"30\r\n{")
            self.close_connection = True

    with HTTPServer(("127.0.0.1", 0), Broken) as server:
        monkeypatch.setattr(ni, "load_link", lambda: {"url": f"http://127.0.0.1:{server.server_port}/exec"})
        server.timeout = 4
        task = Thread(target=server.handle_request, daemon=True)
        task.start()
        new, error = _send(app, ni, "uj", _event())
        task.join(5)
        assert new is None and "nem érhető el" in error

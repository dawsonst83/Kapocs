"""Írás a Google Naptárba: egy kis szkript a felhasználó saját Google-fiókjában (Google Apps Script).

A Kapocs a szkript címére küldi az új, módosított vagy törölt eseményt, és onnan olvassa vissza a
naptárat is. A cím és a kulcs jelszóként kezelendő: külön, csak a tulajdonos által olvasható
fájlban van, nem kerül a beállítások mentésébe, sem a naplóba."""
from .common import *  # noqa: F401,F403

import http.client as _http
import secrets as _secrets
import urllib.error as _uerr
import urllib.parse as _uparse
import urllib.request as _ureq
from datetime import date as _date, timedelta as _td

LINK_FILE = os.path.join(DATA_DIR, "naptar-iras.json")
NEW_SCRIPT_URL = "https://script.google.com/home/projects/create"
MY_SCRIPTS_URL = "https://script.google.com/home"
SCRIPT_VERSION = 2             # 2: e-mailes emlékeztető
_EXEC = re.compile(r"https://script\.google\.com/(?:a/)?macros/(?:[\w.-]+/)?s/[\w-]+/exec")

SCRIPT = r"""// Kapocs - írás a Google Naptárba (2. változat)
// A KULCS olyan, mint egy jelszó: ezt a szkriptet ne oszd meg senkivel.
var KULCS = '__KULCS__';

function doGet() {
  return ContentService.createTextOutput('A Kapocs naptárszkriptje működik.');
}

function doPost(e) {
  var ki;
  try {
    var be = JSON.parse(e.postData.contents);
    if (be.kulcs !== KULCS) ki = {ok: false, kod: 'kulcs', hiba: 'Nem egyezik a kulcs.'};
    else ki = {ok: true, adat: vegez(be)};
  } catch (h) {
    ki = {ok: false, hiba: String((h && h.message) || h)};
  }
  return ContentService.createTextOutput(JSON.stringify(ki)).setMimeType(ContentService.MimeType.JSON);
}

function vegez(be) {
  var naptar = CalendarApp.getDefaultCalendar();
  if (be.mit === 'proba') return {naptar: naptar.getId(), nev: naptar.getName(), valtozat: 2};
  if (be.mit === 'lista') {
    return {naptar: naptar.getId(),
            esemenyek: naptar.getEvents(new Date(be.tol), new Date(be.ig)).map(leir)};
  }
  var zar = LockService.getScriptLock();
  zar.waitLock(15000);
  try {
    if (be.mit === 'uj') return leir(felvesz(naptar, be));
    var ev = keres(naptar, be);
    if (be.mit === 'modosit') return leir(atir(ev, be.esemeny));
    if (be.mit === 'torol') { ev.deleteEvent(); return {}; }
  } finally {
    zar.releaseLock();
  }
  throw new Error('Ismeretlen művelet.');
}

// Az egész napos dátum a szkript időzónájában értendő, mint a CalendarApp dátumai.
function nap(szoveg, plusz) {
  var r = szoveg.split('-');
  return new Date(Number(r[0]), Number(r[1]) - 1, Number(r[2]) + (plusz || 0));
}

function napszoveg(d, plusz) {
  var x = new Date(d.getFullYear(), d.getMonth(), d.getDate() + (plusz || 0));
  return x.getFullYear() + '-' + ('0' + (x.getMonth() + 1)).slice(-2) + '-' + ('0' + x.getDate()).slice(-2);
}

function leir(ev) {
  var egesz = ev.isAllDayEvent();
  return {
    uid: ev.getId(), cim: ev.getTitle(), hely: ev.getLocation(), leiras: ev.getDescription(),
    email: ev.getEmailReminders(),
    egesz: egesz, ismetlodo: ev.isRecurringEvent(), sajat: ev.isOwnedByMe(),
    kezd: egesz ? napszoveg(ev.getAllDayStartDate()) : ev.getStartTime().getTime(),
    veg: egesz ? napszoveg(ev.getAllDayEndDate(), -1) : ev.getEndTime().getTime()
  };
}

// Ha a válasz elveszett, és a Kapocs újra küldi ugyanazt, ne legyen belőle két esemény.
function felvesz(naptar, be) {
  var tar = CacheService.getScriptCache(), u = be.esemeny, ev = null;
  var regi = be.keres ? tar.get(be.keres) : null;
  if (regi) ev = naptar.getEventById(regi);
  if (ev) return atir(ev, u);
  var tobbi = {location: u.hely || '', description: u.leiras || ''};
  ev = u.egesz ? naptar.createAllDayEvent(u.cim, nap(u.kezd), nap(u.veg, 1), tobbi)
               : naptar.createEvent(u.cim, new Date(u.kezd), new Date(u.veg), tobbi);
  if (be.keres) tar.put(be.keres, ev.getId(), 21600);
  if (u.email) emailt(ev, u.email);
  return ev;
}

// Az e-mailes emlékeztetők (percben) cseréje; a telefonos értesítések megmaradnak.
function emailt(ev, percek) {
  var ugro = ev.getPopupReminders();
  if (ev.getEmailReminders().length) ev.removeAllReminders();
  percek.forEach(function (p) { ev.addEmailReminder(p); });
  var maradt = ev.getPopupReminders();
  ugro.forEach(function (p) {
    if (maradt.indexOf(p) < 0) ev.addPopupReminder(Math.max(5, p));
  });
}

// A kezdés alapján keres, így ismétlődő eseménynél csak azt az egy alkalmat találja meg.
function keres(naptar, be) {
  var tol = be.egesz ? nap(be.kezd) : new Date(be.kezd - 60000);
  var ig = be.egesz ? nap(be.kezd, 1) : new Date(be.kezd + 60000);
  var talalt = naptar.getEvents(tol, ig).filter(function (ev) {
    if (ev.getId() !== be.uid || ev.isAllDayEvent() !== be.egesz) return false;
    return be.egesz ? napszoveg(ev.getAllDayStartDate()) === be.kezd
                    : ev.getStartTime().getTime() === be.kezd;
  });
  if (!talalt.length) throw new Error('Ez az esemény ebben az időpontban már nincs a naptárban.');
  return talalt[0];
}

function atir(ev, u) {
  if (ev.getTitle() !== u.cim) ev.setTitle(u.cim);
  if (ev.getLocation() !== (u.hely || '')) ev.setLocation(u.hely || '');
  if (ev.getDescription() !== (u.leiras || '')) ev.setDescription(u.leiras || '');
  var most = leir(ev);
  if (most.egesz !== u.egesz || most.kezd !== u.kezd || most.veg !== u.veg) {
    if (u.egesz) ev.setAllDayDates(nap(u.kezd), nap(u.veg, 1));
    else ev.setTime(new Date(u.kezd), new Date(u.veg));
  }
  if (u.email) emailt(ev, u.email);
  return ev;
}
"""


# ---------------------------------------------------------------- a kapcsolat adatai
def load_link(path: str = None) -> dict:
    try:
        with open(path or LINK_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_link(d: dict, path: str = None):
    path = path or LINK_FILE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)          # kulcs van benne
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, path)


def forget_link(path: str = None):
    try:
        os.remove(path or LINK_FILE)
    except OSError:
        pass


def linked() -> bool:
    d = load_link()
    return bool(d.get("url") and d.get("key"))


def link_key() -> str:
    """A kulcs az első kéréskor készül, és a leválasztásig ugyanaz marad."""
    d = load_link()
    if not d.get("key"):
        d["key"] = _secrets.token_urlsafe(32)
        save_link(d)
    return d["key"]


def script_text(key: str) -> str:
    return SCRIPT.replace("__KULCS__", key)


def clean_url(text: str) -> str:
    """A beillesztett webalkalmazás-cím, vagy ValueError érthető magyarázattal."""
    text = text.strip()
    m = _EXEC.match(text)
    if m:
        return m.group(0)
    if text.endswith("/dev"):
        raise ValueError("Ez a próbacím (/dev). A bevezetés után kapott, /exec végű cím kell.")
    raise ValueError("Ez nem az internetes alkalmazás címe. Így kezdődik: https://script.google.com/macros/s/… "
                     "és /exec a vége.")


# ---------------------------------------------------------------- beszélgetés a szkripttel
def call(link: dict, what: str, timeout: float = 45, **data):
    """Egy kérés a szkriptnek. A kulcs a kérés törzsében megy, sosem a címben. Hibánál ValueError."""
    body = json.dumps(dict(data, mit=what, kulcs=link.get("key", "")), ensure_ascii=False).encode("utf-8")
    req = _ureq.Request(link.get("url", ""), data=body,
                        headers={"Content-Type": "application/json; charset=utf-8",
                                 "User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    try:
        with _ureq.urlopen(req, timeout=timeout) as r:        # a Google átirányít, a válasz ott várja
            raw = r.read(20 * 1024 * 1024).decode("utf-8", "replace")
    except _uerr.HTTPError as e:
        if e.code in (401, 403):
            raise ValueError("a szkript nem érhető el: a hozzáférésnél a „Bárki” kell") from None
        if e.code == 404:
            raise ValueError("ezen a címen nincs szkript (törölted a bevezetést?)") from None
        raise ValueError(f"a Google hibát jelzett ({e.code}), próbáld újra később") from None
    except (OSError, ValueError, _http.HTTPException):
        raise ValueError("nem érhető el (nincs internet?)") from None
    try:
        answer = json.loads(raw)
        ok = answer["ok"]
    except (ValueError, KeyError, TypeError):
        raise ValueError("nem a Kapocs szkriptje válaszolt: a hozzáférésnél a „Bárki” kell, "
                         "és a teljes szkriptet be kell illeszteni") from None
    if not ok:
        if answer.get("kod") == "kulcs":
            raise ValueError("a szkriptben más kulcs van: másold ki újra a szkriptet, és vezesd be új "
                             "verzióként")
        raise ValueError(str(answer.get("hiba") or "ismeretlen hiba"))
    return answer.get("adat") or {}


def _when(v):
    return int(v.timestamp() * 1000) if isinstance(v, datetime) else v.isoformat()


def _from_when(v):
    return _date.fromisoformat(v) if isinstance(v, str) else datetime.fromtimestamp(v / 1000)


def event_from_script(d: dict) -> dict:
    """A szkript eseménye a Kapocs alakjában. A vége szöveg, mert a gyorsítótárba is így kerül."""
    return dict(start=_from_when(d["kezd"]), end=_from_when(d["veg"]).isoformat(), allday=bool(d["egesz"]),
                title=d.get("cim") or "(nincs cím)", where=d.get("hely") or "", desc=d.get("leiras") or "",
                mail=[int(m) for m in d.get("email") or []],
                uid=d.get("uid", ""), rec=bool(d.get("ismetlodo")), own=bool(d.get("sajat")),
                src="google", script=True)


def event_end(e):
    """Az esemény vége date/datetime alakban (egész naposnál az utolsó nap)."""
    v = e.get("end")
    if isinstance(v, str):
        try:
            v = datetime.fromisoformat(v) if "T" in v else _date.fromisoformat(v)
        except ValueError:
            v = None
    if v is None:
        v = e["start"] if e.get("allday") else e["start"] + _td(hours=1)
    return v


def _payload(e):
    return dict(cim=e["title"], hely=e.get("where", ""), leiras=e.get("desc", ""), egesz=bool(e.get("allday")),
                kezd=_when(e["start"]), veg=_when(event_end(e)))


def mail_change(event, old=None):
    """Az e-mailes emlékeztetők új listája (percben), vagy None, ha nem kell hozzájuk nyúlni."""
    new = list(event.get("mail") or [])
    return None if new == list((old or {}).get("mail") or []) else new


def need_mail_script(link: dict):
    """Az e-mailhez a szkript 2. változata kell; a régi szó nélkül kihagyná, ezért még mentés előtt szól."""
    if int(link.get("version") or 1) >= SCRIPT_VERSION:
        return
    version = int(call(link, "proba").get("valtozat") or 1)
    if version < SCRIPT_VERSION:
        raise ValueError("az e-mailes emlékeztetőhöz egyszer frissíteni kell a Google-szkriptet "
                         "(Beállítások → Írás a Google Naptárba). E-mail nélkül most is menthető")
    save_link(dict(link, version=version))


def _which(e):
    return dict(uid=e["uid"], egesz=bool(e.get("allday")), kezd=_when(e["start"]))


def list_events(link: dict, lo, hi):
    """(a naptár azonosítója, események)"""
    d = call(link, "lista", tol=_when(datetime(lo.year, lo.month, lo.day)),
             ig=_when(datetime(hi.year, hi.month, hi.day) + _td(days=1)))
    try:
        return str(d.get("naptar") or ""), [event_from_script(x) for x in d["esemenyek"]]
    except (KeyError, TypeError, ValueError):
        raise ValueError("a szkript válasza hiányos") from None


def same_event(a, b) -> bool:
    return bool(a.get("uid")) and a.get("uid") == b.get("uid") and a["start"] == b["start"]


class CalendarWriter(QObject):
    """Felvétel, módosítás, törlés a háttérben. done: (művelet, küldött esemény, régi, új, hiba)"""
    done = pyqtSignal(str, object, object, object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = 0

    def send(self, what, event=None, old=None):
        self.busy += 1
        threading.Thread(target=self._work, args=(what, event, old), daemon=True).start()

    def _work(self, what, event, old):
        new, err = None, ""
        try:
            data = {}
            if event is not None:
                data["esemeny"] = _payload(event)
                mail = mail_change(event, old)
                if mail is not None:
                    need_mail_script(load_link())
                    data["esemeny"]["email"] = mail
            if old is not None:
                data.update(_which(old))
            elif event is not None:
                data["keres"] = event.get("id", "")
            answer = call(load_link(), what, **data)
            if event is not None:
                new = event_from_script(answer)
        except ValueError as e:
            err = str(e)
        except (KeyError, TypeError):
            err = "a szkript válasza hiányos"
        try:
            self.done.emit(what, event, old, new, err)
        except RuntimeError:                                  # közben kiléptek a programból
            pass


# ---------------------------------------------------------------- beállító ablak
class CalendarLinkDialog(QDialog):
    """Lépésről lépésre: szkript másolása, telepítése a Google-nél, majd a cím ellenőrzése."""
    checked = pyqtSignal(object, object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Írás a Google Naptárba – {APP_NAME}")
        self.setMinimumWidth(620)
        self.checked.connect(self._checked)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        self.state = QLabel()
        self.state.setWordWrap(True)
        v.addWidget(self.state)
        self.update_hint = self._text(
            "<b>Új: e-mailes emlékeztető.</b> Ehhez egyszer frissíteni kell a már meglévő szkriptet:<br>"
            "• „Szkript másolása”, majd „Szkriptszerkesztő megnyitása”, és ott nyisd meg a korábbi szkriptedet;<br>"
            "• jelöld ki az egész kódot (Ctrl+A), illeszd be a helyére az újat (Ctrl+V), és mentsd (Ctrl+S);<br>"
            "• <b>Bevezetés</b> → a bevezetések kezelése (Manage deployments) → ceruza → a verziónál "
            "<b>Új verzió</b> (New version) → <b>Bevezetés</b>. A cím így ugyanaz marad;<br>"
            "• végül itt: „Ellenőrzés és mentés”.")
        v.addWidget(self.update_hint)
        v.addWidget(self._text("<b>1.</b> Másold ki a szkriptet, és nyisd meg a Google szkriptszerkesztőjét."))
        row = QHBoxLayout()
        self.copy_btn = QPushButton("Szkript másolása")
        self.copy_btn.clicked.connect(self.copy_script)
        row.addWidget(self.copy_btn)
        b = QPushButton("Szkriptszerkesztő megnyitása")
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(MY_SCRIPTS_URL if linked() else NEW_SCRIPT_URL)))
        row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(self._text(
            "<b>2.</b> Ott jelöld ki az egész mintakódot (Ctrl+A), illeszd be a helyére a szkriptet (Ctrl+V), "
            "majd mentsd (Ctrl+S)."))
        v.addWidget(self._text(
            "<b>3.</b> Jobb felül a kék <b>Bevezetés</b> gomb, azon belül az új bevezetés (Deploy → New deployment), "
            "a fogaskeréknél "
            "<b>Internetes alkalmazás</b> (Web app).<br>Végrehajtás mint: <b>Én</b> (Me). "
            "Kinek van hozzáférése: <b>Bárki</b> (Anyone). Ezután: <b>Bevezetés</b> (Deploy)."))
        v.addWidget(self._text(
            "<b>4.</b> Engedélyezd a hozzáférést a naptáradhoz. A Google figyelmeztethet, hogy az alkalmazást "
            "nem ellenőrizte: ez a te saját szkripted, a <b>Speciális</b> (Advanced) felirat alatt lehet "
            "továbblépni."))
        v.addWidget(self._text("<b>5.</b> Az internetes alkalmazás kapott <b>címét</b> (/exec a vége) illeszd be ide:"))
        self.url = QLineEdit(str(load_link().get("url") or ""))
        self.url.setPlaceholderText("https://script.google.com/macros/s/…/exec")
        v.addWidget(self.url)
        v.addWidget(self._text(
            "<span style='color:#C0571F'>A címet és a szkriptet kezeld jelszóként. A „Bárki” azt jelenti, hogy a "
            "cím bejelentkezés nélkül hívható, de a benne lévő kulcs nélkül a szkript semmit sem ad ki.</span>"))
        row = QHBoxLayout()
        self.off_btn = QPushButton("Leválasztás")
        self.off_btn.clicked.connect(self.unlink)
        row.addWidget(self.off_btn)
        row.addStretch(1)
        self.ok_btn = QPushButton("Ellenőrzés és mentés")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.check)
        row.addWidget(self.ok_btn)
        b = QPushButton("Bezárás")
        b.clicked.connect(self.reject)
        row.addWidget(b)
        v.addLayout(row)
        self._show_state()

    @staticmethod
    def _text(html):
        lab = QLabel(html)
        lab.setWordWrap(True)
        lab.setTextFormat(Qt.TextFormat.RichText)
        return lab

    def _show_state(self, text=None):
        on = linked()
        self.off_btn.setEnabled(on)
        self.update_hint.setVisible(on and int(load_link().get("version") or 1) < SCRIPT_VERSION)
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.state.setText(text or (f"✓ Összekötve: {load_link().get('name') or 'Google Naptár'}" if on else
                                    "A Kapocsból felvett események a saját Google Naptáradba kerülnek. "
                                    "Egyszer kell beállítani, körülbelül 10 perc."))

    def copy_script(self):
        md = QMimeData()
        md.setText(script_text(link_key()))
        md.setData("x-kde-passwordManagerHint", b"secret")    # a Plasma vágólap-előzményeibe ne kerüljön
        QApplication.clipboard().setMimeData(md)
        self.copy_btn.setText("✓ Kimásolva")

    def check(self):
        try:
            url = clean_url(self.url.text())
        except ValueError as e:
            self._show_state(f"⚠ {e}")
            return
        link = dict(load_link(), url=url)
        if not link.get("key"):
            self._show_state("⚠ Előbb másold ki innen a szkriptet (1. lépés).")
            return
        self.ok_btn.setEnabled(False)
        self._show_state("Ellenőrzés…")
        threading.Thread(target=self._check_work, args=(link,), daemon=True).start()

    def _check_work(self, link):
        answer, err = None, ""
        try:
            answer = call(link, "proba")
        except ValueError as e:
            err = str(e)
        try:
            self.checked.emit(link, answer, err)
        except RuntimeError:                                  # közben bezárták az ablakot
            pass

    def _checked(self, link, answer, err):
        self.ok_btn.setEnabled(True)
        if err or not answer or not answer.get("naptar"):
            self._show_state(f"⚠ Nem sikerült: {err or 'a szkript válasza hiányos'}.")
            return
        save_link(dict(link, calendar=str(answer["naptar"]), name=str(answer.get("nev") or ""),
                       version=int(answer.get("valtozat") or 1)))
        self._show_state()

    def unlink(self):
        forget_link()
        self.url.clear()
        self.copy_btn.setText("Szkript másolása")
        self._show_state("Leválasztva. A szkript a Google-fiókodban még megvan: a script.google.com oldalon "
                         "törölheted.")


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("_")]

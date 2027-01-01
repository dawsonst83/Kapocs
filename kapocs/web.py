"""Kapocs a telefon/tablet böngészőjében: kis, biztonságos weboldal a házi wifin, házon kívül Tailscale-lel.
Kezdőlap kicsiben, letöltés indítása linkről, fájlok böngészése/letöltése/feltöltése, távirányító.

Biztonság: csak helyi hálózatról (privát IP) vagy a gép saját Tailscale-hálózatáról, HTTPS (a Kapocs saját tanúsítványával),
párosítás egyszer használatos, 10 percig élő PIN-kóddal (a QR-kód a gép képernyőjén tartalmazza), utána hosszú életű,
csak a lenyomatával tárolt munkamenet-süti; minden módosító kérés CSRF-tokennel."""
from .naptar import *  # noqa: F401,F403
from . import nyelv, rejtett
from .nyelv import tr
from .telefon_listak import MOST_BYTES, lists_html, read_ops

import html as _html
import fcntl as _fcntl
import hmac as _hmac
import ipaddress as _ip
import struct as _struct
from urllib.parse import quote as _quote, unquote as _unquote

WEB_PORT = 53318
COOKIE = "kapocs"
SESSION_DAYS = 90                # ennyi nap használat nélkül újra párosítani kell
TAILSCALE_IF = "tailscale0"       # a Tailscale hálózati csatolója
TAILSCALE_NET = _ip.ip_network("100.64.0.0/10")      # ebből a tartományból kapnak címet a Tailscale-eszközök
# Mihez férhet hozzá a Tailscale-en csatlakozó telefon: (kulcs, alapérték, felirat) – telefon_tailscale.py
AWAY_KEY, AWAY_FOLDERS_KEY = "tailscale/enabled", "tailscale/folders"
AWAY_RIGHTS = (("downloads", True, "Letöltés indítása és a letöltések állapota"),
               ("home", True, "Kezdőlap (csak a kipipált kártyák)"),
               ("lists", True, "Listák pipálása és bővítése (a szöveges jegyzetek nem látszanak)"),
               ("remote", False, "Távirányító (vágólap olvasása és írása, zárolás)"),
               ("files", False, "Fájlok megnézése és letöltése, csak ezekből a mappákból:"),
               ("upload", False, "Feltöltés is a telefonról ezekbe a mappákba"))
ALL_RIGHTS = frozenset(key for key, _default, _text in AWAY_RIGHTS)
PIN_MINUTES = 10                  # ennyi ideig él egy párosító PIN-kód; sikeres párosítás után azonnal új kell
PIN_TOTAL_FAILS, PIN_PAUSE = 20, 900      # bármennyi eszközről összesen ennyi hiba után szünetel a párosítás (mp)


def _esc(s) -> str:
    return _html.escape(str(s), quote=True)


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def lan_url(port: int = WEB_PORT) -> str:
    return f"https://{local_ipv4() or '127.0.0.1'}:{port}"


def tailscale_ipv4(interface: str = TAILSCALE_IF) -> str:
    """A gép saját címe a Tailscale-hálózaton; "" ha nincs telepítve vagy nincs bekapcsolva."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            raw = _fcntl.ioctl(s.fileno(), 0x8915, _struct.pack("256s", interface.encode()[:15]))   # SIOCGIFADDR
        ip = socket.inet_ntoa(raw[20:24])
    except OSError:
        return ""
    return ip if _ip.ip_address(ip) in TAILSCALE_NET else ""


def away_rights(st) -> frozenset:
    """A Tailscale-en engedélyezett részek; üres, ha az egész ki van kapcsolva."""
    if not st.value(AWAY_KEY, True, type=bool):
        return frozenset()
    rights = {key for key, default, _t in AWAY_RIGHTS if st.value(f"tailscale/{key}", default, type=bool)}
    if "files" not in rights:
        rights.discard("upload")
    return frozenset(rights)


def away_folders(st) -> list:
    """A Tailscale-en megnyitható mappák; alapból csak a letöltések / kapott fájlok mappája."""
    try:
        chosen = json.loads(str(st.value(AWAY_FOLDERS_KEY, "") or "null"))
    except ValueError:
        chosen = []
    return [str(p) for p in chosen] if isinstance(chosen, list) else [save_dir()]


def peer_allowed(peer: str, local: str) -> bool:
    """Helyi hálózati cím, vagy olyan Tailscale-eszköz, amelyik a gép Tailscale-címére csatlakozott.
    A 100.64.0.0/10 tartományt szolgáltatók is használják, ezért a feladó címe egyedül nem elég."""
    try:
        ip = _ip.ip_address(peer)
    except ValueError:
        return False
    if ip.version == 4 and ip in TAILSCALE_NET:
        own = tailscale_ipv4()
        return bool(own) and local == own
    return ip.is_private or ip.is_loopback or ip.is_link_local


def qr_pixmap(text: str, px: int = 220):
    """QR-kód képként (a python-qrcode csomaggal), vagy None, ha nincs meg."""
    try:
        import qrcode
    except ImportError:
        return None
    q = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    q.add_data(text)
    q.make(fit=True)
    m = q.get_matrix()
    n = len(m)
    img = QPixmap(px, px)
    img.fill(QColor("white"))
    p = QPainter(img)
    cell = px / n
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("black"))
    from PyQt6.QtCore import QRectF
    for y, row in enumerate(m):
        for x, v in enumerate(row):
            if v:
                p.drawRect(QRectF(x * cell, y * cell, cell + 0.4, cell + 0.4))
    p.end()
    return img


def _svg(name, color="currentColor", size=20):
    try:
        with open(os.path.join(ICON_DIR, name + ".svg"), encoding="utf-8") as f:
            s = f.read()
    except OSError:
        return ""
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = s.replace('width="24"', f'width="{size}"').replace('height="24"', f'height="{size}"')
    return s.replace('stroke="currentColor"', f'stroke="{color}"')


class WebBridge(QObject):
    """A webszerver (másik szál) kérései a felület felé – a fő szálon futnak le."""
    sig_call = pyqtSignal(object)

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self.suspended = False
        self.sig_call.connect(self._run)

    def _run(self, job):
        fn, box, ev = job
        try:
            box.append(None if self.suspended else fn())
        except Exception as e:                       # noqa: BLE001 – a hiba a kérésnek szól
            box.append(e)
        ev.set()

    def call(self, fn, timeout=5):
        box, ev = [], threading.Event()
        try:
            self.sig_call.emit((fn, box, ev))
        except RuntimeError:
            return None
        ev.wait(timeout)
        return box[0] if box and not isinstance(box[0], Exception) else None


class _WebServer(LimitedServer):
    def __init__(self, *args, **kwargs):
        self.connections = set()
        self.stopping = False
        super().__init__(*args, **kwargs)

    def process_request_thread(self, request, client_address):
        with self._open_lock:
            self.connections.add(request)
            stopping = self.stopping
        try:
            if stopping:
                request.close()
            super().process_request_thread(request, client_address)
        finally:
            with self._open_lock:
                self.connections.discard(request)

    def disconnect_all(self):
        import socket
        with self._open_lock:
            self.stopping = True
            connections = list(self.connections)
        for conn in connections:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            conn.close()


class WebCompanion:
    def __init__(self, ctrl, data_dir):
        self.ctrl = ctrl
        self.data_dir = data_dir
        self.bridge = WebBridge(ctrl)
        self.httpd = None
        self._pin, self._pin_until = "", 0.0         # csak a memóriában él, lemezre nem kerül
        self.fails = {}                              # ip -> (db, tiltás vége)
        self.total_fails, self.pause_until = 0, 0.0  # minden cím együtt: a címét váltogató próbálkozó ellen
        self.lock = threading.RLock()

    # --- beállítások (szálbiztos QSettings-példány kérésenként)
    @staticmethod
    def st():
        return QSettings(APP_ID, APP_ID)

    @staticmethod
    def _clock() -> float:
        return time.clock_gettime(time.CLOCK_BOOTTIME)      # az alvás ideje is számít, az óra átállítása nem

    def _live_pin(self) -> str:
        """Az érvényes PIN, vagy "" (lejárt, vagy még nem kérte a Telefon oldal): ilyenkor nem lehet párosítani."""
        return self._pin if self._clock() < self._pin_until else ""

    def pin(self) -> str:
        """A gépen megjelenő PIN-kód; ha a régi lejárt vagy már felhasználták, újat ad."""
        with self.lock:
            if not self._live_pin():
                self.new_pin()
            return self._pin

    def new_pin(self):
        with self.lock:
            old = self._pin
            while self._pin == old:
                self._pin = f"{secrets.randbelow(10 ** 6):06d}"
            self._pin_until = self._clock() + PIN_MINUTES * 60

    def sessions(self) -> dict:
        with self.lock:
            try:
                d = json.loads(str(self.st().value("web/sessions", "{}") or "{}"))
                return d if isinstance(d, dict) else {}
            except ValueError:
                return {}

    def save_sessions(self, d):
        with self.lock:
            self.st().setValue("web/sessions", json.dumps(d, ensure_ascii=False))

    def pair_url(self, base: str = "") -> str:
        return f"{base or lan_url(self.port)}/parositas?pin={self.pin()}"

    def tailscale_url(self) -> str:
        """A házon kívül is működő cím; "" ha a gépen nem fut a Tailscale."""
        ip = tailscale_ipv4()
        return f"https://{ip}:{self.port}" if ip else ""

    # --- indítás / leállítás
    def start(self, port=WEB_PORT):
        if self.httpd:
            return ""
        self.port = port
        self.st().remove("web/pin")                  # a 3.4.1-ig használt, állandó PIN
        cert = ensure_cert(os.path.join(self.data_dir, "localsend"))
        if not cert:
            return "Nincs tanúsítvány (hiányzik az openssl?)."
        try:
            srv = _WebServer(("0.0.0.0", port), _WebHandler)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert[0], cert[1])
            srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
        except OSError as e:
            return f"A {port}-es port nem nyitható meg: {e}"
        srv.app = self
        self.bridge.suspended = False
        self.httpd = srv
        threading.Thread(target=srv.serve_forever, name="kapocs-web", daemon=True).start()
        return ""

    def stop(self):
        if self.httpd:
            try:
                self.httpd.disconnect_all()
                self.httpd.shutdown()
                self.httpd.server_close()
            except OSError:
                pass
            self.httpd = None

    # --- hitelesítés
    def check_session(self, token):
        if not token or self.bridge.suspended:
            return None
        key = _sha(token)
        with self.lock:
            d = self.sessions()
            s = d.get(key)
            if not s:
                return None
            if time.time() - s.get("last", 0) > SESSION_DAYS * 86400:
                d.pop(key)
                self.save_sessions(d)
                return None
            if time.time() - s.get("last", 0) > 600:          # 10 percenként jegyzi a használatot
                s["last"] = time.time()
                self.save_sessions(d)
            return key

    def logout(self, session_key: str):
        if not session_key:
            return
        with self.lock:
            d = self.sessions()
            if session_key in d:
                d.pop(session_key, None)
                self.save_sessions(d)

    def try_pin(self, ip, pin, name):
        with self.lock:
            if self.bridge.suspended:
                return None, "A webes elérés leállt."
            n, until = self.fails.get(ip, (0, 0))
            until = max(until, self.pause_until)
            if time.time() < until:
                return None, f"Túl sok hibás próbálkozás. Várj {int(until - time.time()) + 1} mp-et."
            live = self._live_pin()
            if not live or not secrets.compare_digest(str(pin).encode(), live.encode()):
                n += 1
                self.total_fails += 1
                if self.total_fails >= PIN_TOTAL_FAILS:
                    self.total_fails, self.pause_until = 0, time.time() + PIN_PAUSE
                self.fails[ip] = (n, time.time() + (30 * (n - 4) if n >= 5 else 0))
                return None, "Hibás PIN-kód, vagy már lejárt. A mostani kódot a gépen, a Telefon oldalon látod."
            self.fails.pop(ip, None)
            self.total_fails = 0
            self._pin, self._pin_until = "", 0.0             # egyszer használatos
            token = secrets.token_urlsafe(32)
            d = self.sessions()
            d[_sha(token)] = dict(name=(name or "Telefon")[:40], created=time.time(), last=time.time(), ip=ip)
            self.save_sessions(d)
        self.bridge.call(lambda: self.ctrl._notify("Új eszköz párosítva", f"{name or 'Telefon'} ({ip})",
                                                    self.ctrl.app_icon, 6000), timeout=1)
        return token, ""

    @staticmethod
    def csrf(session_key: str) -> str:
        return _hmac.new(session_key.encode(), b"csrf", hashlib.sha256).hexdigest()[:32]

    # --- letöltések (a letöltéskezelő a fő szálon él)
    def add_download(self, text: str, fmt: str = "mp4"):
        """A telefonról küldött link letöltése: (név, hiba)."""
        out = self.bridge.call(lambda: start_download(self.ctrl.downloads, text, fmt), timeout=20)
        name, error = out or ("", "A Kapocs most nem válaszolt. Nézd meg a listában, hogy elindult-e.")
        return name, tr(error)

    def downloads(self):
        return self.bridge.call(lambda: download_rows(self.ctrl.downloads)) or []

    # --- adatok
    def roots(self):
        """A böngészhető helyek: Saját mappa, a mentési mappa és a sávba kitett meghajtók."""
        st = self.st()
        try:
            chosen = json.loads(str(st.value("files/drives", "[]") or "[]"))
        except ValueError:
            chosen = []
        out = [(tr("Saját mappa"), os.path.expanduser("~"))]
        sd = save_dir()
        if os.path.isdir(sd) and sd != os.path.expanduser("~"):
            out.append((tr(f"Kapott fájlok ({short_path(sd)})"), sd))
        for d in usable_drives():
            if d.key in chosen and d.key != HOME_KEY:
                out.append((d.label, d.path))
        return out

    def away_roots(self):
        """A Tailscale-en engedélyezett helyek: a kipipált böngészhető helyek és a külön hozzáadott mappák."""
        chosen = {os.path.realpath(p): p for p in away_folders(self.st())}
        out = [(n, p) for n, p in self.roots() if chosen.pop(os.path.realpath(p), None) is not None]
        return out + [(os.path.basename(p.rstrip("/")) or p, p) for p in chosen.values() if os.path.isdir(p)]

    def allowed(self, path: str, roots=None):
        """A valódi útvonal, ha a böngészhető helyek valamelyikén van; különben None.
        Rejtett fájl és mappa (.ssh, .config, böngészőprofil…) kézzel beírt címmel sem érhető el:
        onnan kulcsokat lehetne elvinni, oda pedig bejelentkezéskor lefutó fájlt lehetne tenni."""
        real = os.path.realpath(path)
        for _n, r in self.roots() if roots is None else roots:
            rr = os.path.realpath(r)
            if real == rr:
                return real
            base = rr.rstrip(os.sep) + os.sep
            if real.startswith(base) and not any(p.startswith(".") for p in real[len(base):].split(os.sep)):
                return real
        return None

    def cards(self, away: bool):
        """A telefonos Kezdőlap kártyái (a Kezdőlap a fő szálon él); None: a Kapocs nem válaszolt."""
        from .telefon_kartyak import phone_cards
        return self.bridge.call(lambda: phone_cards(self.ctrl, away))

    def lists(self, ops=()):
        """A pipálható listák, előtte a telefonon tett változások beírva; None: a Kapocs nem válaszolt."""
        return self.bridge.call(lambda: self.ctrl.notes.from_phone(ops))


LINK_RE = re.compile(r"(?:https?://|magnet:\?)\S+", re.I)


def start_download(mgr, text: str, fmt: str = "mp4"):
    """Link, magnet vagy felismert videólink letöltése, a gépen felugró kérdés nélkül: (név, hiba).
    A szövegben más is lehet a link mellett (megosztáskor sok alkalmazás a címet is elküldi)."""
    from .fajltarhely import is_hoster_url
    from .torrent import FOLDER_KEY, is_magnet
    from .video import is_video_url
    m = LINK_RE.search(text or "")
    if not m or len(m.group(0)) > 8192:
        return "", "Ebben nincs letölthető link (https://… vagy magnet:…)."
    url = m.group(0)
    try:
        if is_magnet(url):
            from .letoltes_vezerlok import type_folder
            folder = type_folder("Torrent") or str(QSettings(APP_ID, APP_ID).value(FOLDER_KEY, "") or "")
            if not os.path.isdir(folder):
                folder = save_dir()
            item = mgr.add_torrent(url, folder, priorities=[], source_tag="telefon")   # []: minden fájl kell
        elif is_video_url(url):
            item = mgr.add_video(url, fmt, source="telefon")
        elif is_hoster_url(url):
            return "", "Ennél a fájltárhelynél a gépen kell ellenőrzőkódot megadni, ezért telefonról nem indítható."
        else:
            item = mgr.add(url, source="telefon")
    except ValueError as e:
        return "", str(e)
    return item.name or url, ""


def download_rows(mgr, limit: int = 30) -> list:
    """A legutóbbi letöltések a telefonos oldalnak, a legújabb elöl."""
    from .letoltes import STATE_TEXT
    words = dict(STATE_TEXT, seeding="Kész, visszaoszt", seed_wait="Kész, visszaosztásra vár")
    rows = []
    for d in [d for d in mgr.items if d.state != "cancelled"][:limit]:
        complete = d.state in ("done", "seeding", "seed_wait")
        pct = 100 if complete else min(99, int(100 * d.done / d.total)) if d.total > 0 else None
        parts = [d.error if d.state in ("error", "waiting") and d.error else words.get(d.state, d.state)]
        if d.state == "running":
            if pct is not None:
                parts.append(f"{pct}%")
            parts.append(human_size(d.done) + (f" / {human_size(d.total)}" if d.total else ""))
            parts.append(f"{human_size(d.speed)}/s")
        elif complete and d.total:
            parts.append(human_size(d.total))
        rows.append(dict(name=d.name or d.url, text=" · ".join(tr(p) for p in parts), pct=pct, error=d.state == "error",
                         moving=d.state == "running" and d.speed > 0, transferred=d.done))
    return rows


def greeting(hour: int) -> str:
    return ("Jó reggelt" if 5 <= hour < 10 else "Szép napot" if 10 <= hour < 18
            else "Jó estét" if 18 <= hour < 23 else "Jó éjszakát")


# ---------------------------------------------------------------- HTML
CSS = """
:root{--bg:#EEF4F2;--card:#fff;--txt:#1d2329;--mut:#5d6670;--acc:#1f7fd1;--bd:#e3e7eb}
@media (prefers-color-scheme:dark){:root{--bg:#14181c;--card:#1f252b;--txt:#e6e9ed;--mut:#9aa3ad;--acc:#6cb8f0;--bd:#2c333a}}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,"Noto Sans",sans-serif;
background:var(--bg);color:var(--txt)}a{color:var(--acc);text-decoration:none}
header{display:flex;align-items:center;gap:10px;padding:14px 16px;position:sticky;top:0;
background:var(--bg);z-index:2}header h1{font-size:19px;margin:0;flex:1}
nav{display:flex;gap:6px;padding:0 12px 10px;overflow-x:auto}nav a{padding:8px 14px;border-radius:20px;
background:var(--card);border:1px solid var(--bd);white-space:nowrap;color:var(--txt);font-size:15px}
nav a.on{background:var(--acc);color:#fff;border-color:var(--acc)}
main{padding:0 12px 40px;max-width:760px;margin:0 auto}.card{background:var(--card);border:1px solid var(--bd);
border-radius:16px;padding:14px 16px;margin-bottom:12px}.mut{color:var(--mut);font-size:14px}
.big{font-size:28px;font-weight:700;overflow-wrap:anywhere}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.bar{height:8px;background:var(--bd);border-radius:4px;overflow:hidden;margin-top:6px}
.bar i{display:block;height:100%;background:var(--acc)}
.row{display:flex;align-items:center;gap:12px;padding:11px 4px;border-bottom:1px solid var(--bd);color:var(--txt)}
.row:last-child{border-bottom:0}.row .n{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
button,.btn{font:inherit;font-size:16px;padding:12px 16px;border-radius:12px;border:1px solid var(--bd);
background:var(--card);color:var(--txt);min-height:46px;cursor:pointer}
button.pri,.btn.pri{background:var(--acc);border-color:var(--acc);color:#fff}
button.link{background:none;border:0;padding:4px 0;min-height:0;font-size:14px;color:var(--mut)}
input,textarea{font:inherit;font-size:16px;width:100%;padding:12px;border-radius:12px;border:1px solid var(--bd);
background:var(--card);color:var(--txt)}textarea{min-height:110px}
.ev{display:flex;gap:10px;padding:6px 0}.ev b{min-width:62px}.msg{padding:10px 12px;border-radius:10px;
background:#e8f5e9;color:#1e6b33;margin-bottom:10px}.err{background:#fdecea;color:#a3271b}
"""


TABS = (("/", "Kezdőlap", "house", "home"), ("/listak", "Listák", "list-checks", "lists"), ("/letoltesek", "Letöltések", "download", "downloads"),
        ("/fajlok", "Fájlok", "folder", "files"), ("/tavvezerlo", "Távirányító", "radio", "remote"))


def transfer_css():
    """A telefonon a sávok a választott színnel, könnyű CSS-animációval futnak."""
    from .profil import eco
    from .atviteli_uveg import PALETTES, values
    from .porszallas import COLOR_KEY, STYLE_KEY, tones
    st = WebCompanion.st()
    if not st.value("opt/transfer_glass", True, type=bool):
        return ""
    style = str(st.value(STYLE_KEY, "sandflow"))
    key = "opt/" + ("strand" if style == "strands" else style) + "_color" if style in PALETTES else COLOR_KEY
    shades = tones(st.value(key, "rainbow" if key == COLOR_KEY else "")) or PALETTES.get(style, ("#ffba58", "#ffe4a0"))
    rate, density, opacity, glint = values(st)
    css = f"""
.transfer[hidden]{{display:none}}
.transfer{{display:flex;height:14px;border-radius:7px;--sand:{shades[0]};--spark:{shades[-1]}}}
.transfer i{{background:linear-gradient(#fff8,transparent 58%,#fff3),var(--acc);
box-shadow:inset -12px 0 11px rgba(255,255,255,{opacity/100}),inset -2px 0 rgba(255,255,255,{glint/100})}}
"""
    if st.value("glass/reduced", False, type=bool) or eco(st):
        return css
    tile = max(18, round(4200/density))
    return css + f"""
@media(prefers-reduced-motion:no-preference){{
.transfer.moving:after{{content:"";flex:1;background:
radial-gradient(circle at 16% 23%,var(--sand) 1px,transparent 1.6px),
radial-gradient(circle at 47% 74%,var(--spark) 1px,transparent 1.7px),
radial-gradient(circle at 82% 50%,var(--sand) .7px,transparent 1.5px);
background-size:{tile}px 100%;animation:flow {tile/rate:.3f}s linear infinite}}
@keyframes flow{{to{{background-position:-{tile}px 0}}}}
}}
"""


def page(title, body, active="", authed=True, csrf="", rights=ALL_RIGHTS):
    extra_css = transfer_css() if active in ("/letoltesek", "/fajlok") else ""
    tabs = [(href, name, icon) for href, name, icon, right in TABS if right in rights]
    nav = "".join(f'<a class="{"on" if active == href else ""}" href="{href}">{_svg(ic, size=16)} {tr(t)}</a>'
                  for href, t, ic in tabs) if authed else ""
    logout = (f'<form method=post action=/kilepes style="margin:0">'
              f'<input type=hidden name=csrf value="{_esc(csrf)}">'
              f'<button class=link type=submit>{tr("Kilépés")}</button></form>') if authed else ""
    return (f'<!doctype html><html lang="{nyelv.language}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="csrf" content="{_esc(csrf)}"><title>{_esc(tr(title))} – Kapocs</title>'
            f'<style>{CSS}{extra_css}</style></head><body><header>{_svg("message-circle", "#1f7fd1", 26)}'
            f'<h1>Kapocs</h1>{logout}</header>'
            f'<nav>{nav}</nav><main>{body}</main></body></html>')


JS_CARDS = """
<script>
const esc=v=>String(v??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const bar=p=>p===null||p===undefined?'':`<div class=bar><i style="width:${Math.max(0,Math.min(100,Number(p)||0))}%"></i></div>`;
const card=c=>`<div class=card><div style="display:flex;gap:10px"><b style="flex:1;overflow-wrap:anywhere">${esc(c.title)}</b><span class=mut>${esc(c.side)}</span></div>`
+(c.big?`<div class=big>${esc(c.big)}</div>`:'')+bar(c.pct)
+c.lines.map(l=>`<div class=mut style="margin-top:4px;overflow-wrap:anywhere">${esc(l)}</div>`).join('')
+c.rows.map(r=>`<div style="margin-top:8px"><div style="display:flex;gap:10px"><span style="flex:1;min-width:0;overflow-wrap:anywhere">${esc(r[0])}</span><span class=mut style="text-align:right;max-width:60%">${esc(r[1])}</span></div>${bar(r[2])}</div>`).join('')
+(c.link?`<p style="margin:10px 0 0"><a class=btn style="display:block;text-align:center" target=_blank rel="noopener noreferrer" href="${esc(c.link)}">Megnyitás</a></p>`:'')+'</div>';
let last='';
async function t(){try{const r=await fetch('/api/kartyak');if(!r.ok)return;const s=await r.json();
document.getElementById('hello').textContent=s.hello;document.getElementById('date').textContent=s.date;
const h=s.cards.map(card).join('')||'<div class=card><span class=mut>Nincs kiválasztott kártya. A gépen: Telefon és tablet → Tailscale.</span></div>';
if(h!==last){last=h;document.getElementById('cards').innerHTML=h}}catch(e){}}
t();setInterval(t,3000);
</script>"""


def dashboard_html():
    return '<div class=card><div class=big id=hello>…</div><div class=mut id=date></div></div><div id=cards></div>' + nyelv.web(JS_CARDS)


def downloads_html():
    return nyelv.web('<div class=card><b>Új letöltés a gépre</b><p class=mut>Illeszd be a fájl linkjét, egy magnet linket '
            'vagy egy felismert videólinket. Torrentnél minden fájl letöltődik.</p>'
            '<textarea id=u placeholder="https://… vagy magnet:?…" autocapitalize=off autocorrect=off '
            'spellcheck=false oninput="yt()"></textarea>'
            '<p id=fmt hidden><label><input type=radio name=f value=mp4 checked style="width:auto"> MP4 videó</label> '
            '&nbsp; <label><input type=radio name=f value=mp3 style="width:auto"> MP3 hang</label></p>'
            '<p><button class=pri id=go style="width:100%" onclick="add()">Letöltés indítása</button></p>'
            '<div id=m></div></div><div class=card><b>Letöltések</b><div id=l class=mut>…</div></div>'
            """<script>
const csrf=document.querySelector('meta[name=csrf]').content,$=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function yt(){$('fmt').hidden=!/youtu\\.?be/i.test($('u').value)}
function msg(t,bad){$('m').className='msg'+(bad?' err':'');$('m').textContent=t}
async function add(){const v=$('u').value.trim();if(!v)return;$('go').disabled=true;
try{const r=await fetch('/api/letoltes',{method:'POST',body:JSON.stringify({link:v,
format:document.querySelector('input[name=f]:checked').value}),
headers:{'X-CSRF':csrf,'Content-Type':'application/json'}});
if(!r.ok)throw 0;const j=await r.json();
if(j.error)msg(j.error,true);else{msg('A letöltések közé került: '+j.name);$('u').value='';yt()}}
catch(e){msg('Nem sikerült elküldeni a gépnek. Nézd meg a listában, mielőtt újra küldöd.',true)}
$('go').disabled=false;list()}
let previous=new Map();
async function list(){try{const r=await fetch('/api/letoltesek');if(!r.ok)return;const a=await r.json();
$('l').innerHTML=a.length?a.map(d=>`<div style="margin:12px 0"><div style="color:var(--txt);overflow-wrap:anywhere">${esc(d.name)}</div><div${d.error?' style="color:#c0392b"':''}>${esc(d.text)}</div>${d.pct===null?'':`<div class="bar transfer ${d.moving&&previous.get(d.name)!==d.transferred?'moving':''}"><i style="width:${Number(d.pct)||0}%"></i></div>`}</div>`).join(''):'Még nincs letöltés.';previous=new Map(a.map(d=>[d.name,d.transferred]))}
catch(e){}}
list();setInterval(list,3000);
</script>""")


JS_UPLOAD = """
<script>
const csrf=document.querySelector('meta[name=csrf]').content;
async function up(dir){const f=document.getElementById('f').files;const st=document.getElementById('st');
for(let i=0;i<f.length;i++){st.textContent=`Feltöltés: ${f[i].name} (${i+1}/${f.length})…`;
const meter=document.getElementById('uploadMeter'),fill=meter.firstElementChild;
meter.hidden=false;fill.style.width='0%';
const ok=await new Promise(resolve=>{
 const xhr=new XMLHttpRequest();
 xhr.open('PUT','/feltoltes?p='+encodeURIComponent(dir)+'&name='+encodeURIComponent(f[i].name));
 xhr.setRequestHeader('X-CSRF',csrf);
 let idle;
 xhr.upload.onprogress=e=>{
   if(!e.lengthComputable||!e.total)return;
   const pct=Math.min(99,Math.floor(100*e.loaded/e.total));
   fill.style.width=pct+'%';meter.classList.add('moving');
   st.textContent=f[i].name+' · '+pct+'%';
   clearTimeout(idle);idle=setTimeout(()=>meter.classList.remove('moving'),4000);
 };
 xhr.onloadend=()=>{clearTimeout(idle);meter.classList.remove('moving');resolve(xhr.status>=200&&xhr.status<300)};
 xhr.send(f[i]);
});
if(!ok){st.textContent='Hiba: '+f[i].name;return}
fill.style.width='100%';}
st.textContent='Kész!';setTimeout(()=>location.reload(),600)}
</script>"""


def files_html(app, path, roots=None, upload=True):
    roots = app.roots() if roots is None else roots
    if not path:
        rows = "".join(f'<a class=row href="/fajlok?p={_quote(p)}">{_svg("hard-drive")}'
                       f'<span class=n>{_esc(n)}</span><span class=mut>›</span></a>' for n, p in roots)
        rows = rows or f'<span class=mut>{tr("Nincs engedélyezett mappa.")}</span>'
        return f'<div class=card>{rows}</div><p class=mut>{tr("Csak a Kapocs sávjába kitett meghajtók látszanak.")}</p>'
    real = app.allowed(path, roots)
    if not real or not os.path.isdir(real):
        return f'<div class="msg err">{tr("Ez a mappa nem érhető el.")}</div>'
    try:
        names = sorted(os.listdir(real), key=lambda n: (not os.path.isdir(os.path.join(real, n)), n.lower()))
    except OSError as e:
        return f'<div class="msg err">{tr("Nem olvasható:")} {_esc(e)}</div>'
    up = os.path.dirname(real)
    rows = [f'<a class=row href="/fajlok{"?p=" + _quote(up) if app.allowed(up, roots) else ""}">'
            f'{_svg("arrow-up")}<span class=n>{tr("Vissza")}</span></a>']
    listed = rejtett.names(real)
    for n in names:
        if n.startswith(".") or n in listed:
            continue
        full = os.path.join(real, n)
        if os.path.isdir(full):
            rows.append(f'<a class=row href="/fajlok?p={_quote(full)}">{_svg("folder", "#E8437F")}'
                        f'<span class=n>{_esc(n)}</span><span class=mut>›</span></a>')
        else:
            try:
                size = human_size(os.path.getsize(full))
            except OSError:
                size = ""
            rows.append(f'<a class=row href="/letoltes?p={_quote(full)}">{_svg("download")}'
                        f'<span class=n>{_esc(n)}</span><span class=mut>{size}</span></a>')
    listing = f'<div class=mut style="margin:0 4px 8px">{_esc(real)}</div>'
    if not upload:
        return listing + f'<div class=card>{"".join(rows[:2000])}</div>'
    return (listing +
            f'<div class=card><label class=btn style="display:block;text-align:center">'
            f'{_svg("upload")} {tr("Feltöltés ide a telefonról")}<input id=f type=file multiple hidden '
            f'data-dir="{_esc(real)}" onchange="up(this.dataset.dir)"></label><div class=mut id=st style="margin-top:8px"></div>'
            '<div id=uploadMeter hidden class="bar transfer"><i></i></div></div>'
            f'<div class=card>{"".join(rows[:2000])}</div>' + nyelv.web(JS_UPLOAD))


def remote_html(msg=""):
    return (('<div class=msg>' + _esc(msg) + '</div>' if msg else '') +
            nyelv.web('<div class=card><b>Vágólap</b><p class=mut>Írj vagy illessz be szöveget, és a gép vágólapjára '
            'kerül. Lent a gép vágólapján lévő szöveget látod.</p>'
            '<textarea id=t placeholder="Szöveg vagy link…"></textarea><p style="display:flex;gap:8px">'
            '<button class=pri onclick="send()">Küldés a gépre</button>'
            '<button onclick="getc()">Gép vágólapja</button></p><div id=pc class=mut></div></div>'
            """<div class=card><b>Média a gépen</b><p>
            <button onclick="act('/api/media?action=Previous')">Előző</button>
            <button onclick="act('/api/media?action=PlayPause')">Lejátszás / szünet</button>
            <button onclick="act('/api/media?action=Next')">Következő</button></p></div>"""
            '<div class=card><b>A gép</b><p style="display:flex;gap:8px;flex-wrap:wrap">'
            '<button onclick="act(\'/api/zar\')">Kapocs zárolása</button>'
            '<button onclick="act(\'/api/kepernyozar\')">Képernyő zárolása</button></p>'
            '<div id=r class=mut></div></div>'
            """<script>const csrf=document.querySelector('meta[name=csrf]').content;
async function act(u){const r=await fetch(u,{method:'POST',headers:{'X-CSRF':csrf}});
document.getElementById('r').textContent=r.ok?'Kész.':'Nem sikerült.'}
async function send(){const v=document.getElementById('t').value;if(!v)return;
const r=await fetch('/api/vagolap',{method:'POST',body:v,headers:{'X-CSRF':csrf,'Content-Type':'text/plain'}});
document.getElementById('pc').textContent=r.ok?'A gép vágólapjára került.':'Nem sikerült.'}
async function getc(){const r=await fetch('/api/vagolap');const t=await r.text();
document.getElementById('t').value=t;document.getElementById('pc').textContent=t?'Átmásolva a mezőbe – innen kimásolhatod.':'A gép vágólapja üres.'}
</script>"""))


def login_html(pin="", err=""):
    return (('<div class="msg err">' + _esc(tr(err)) + '</div>' if err else '') +
            nyelv.web('<div class=card><h2 style="margin-top:0">Párosítás</h2><p class=mut>Add meg a PIN-kódot, amit a gépen, '
            'a Kapocs <b>Telefon</b> oldalán látsz (a QR-kód beolvasásakor magától kitöltődik).</p>'
            '<form method=post action=/parositas><p><input name=pin inputmode=numeric autocomplete=one-time-code '
            f'maxlength=6 placeholder="PIN-kód" value="{_esc(pin)}"></p><p><input name=name maxlength=40 '
            'placeholder="Az eszköz neve (pl. Telefonom)"></p><p><button class=pri style="width:100%">Párosítás'
            '</button></p></form></div>'))


# ---------------------------------------------------------------- kéréskezelő
# melyik címhez melyik engedély kell (Tailscale-en; a házi hálózaton minden engedélyezett)
GET_RIGHTS = {"/": "home", "/api/kartyak": "home", "/listak": "lists", "/api/listak": "lists", "/letoltesek": "downloads", "/api/letoltesek": "downloads",
              "/fajlok": "files", "/letoltes": "files", "/tavvezerlo": "remote", "/api/vagolap": "remote"}
POST_RIGHTS = {"/api/media": "remote", "/api/letoltes": "downloads", "/api/listak": "lists", "/api/vagolap": "remote", "/api/zar": "remote",
               "/api/kepernyozar": "remote"}
NOT_ALLOWED = ("<div class=card><b>Ez Tailscale-en nincs engedélyezve.</b><p class=mut>A gépen, a Kapocsban: "
               "Telefon és tablet → Tailscale.</p></div>")


class _WebHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Kapocs"

    def setup(self):
        self.request.settimeout(120)
        if isinstance(self.request, ssl.SSLSocket):
            self.request.do_handshake()
        super().setup()

    def log_message(self, *a):
        pass

    @property
    def app(self) -> WebCompanion:
        return self.server.app

    def _lan_only(self):
        try:
            return peer_allowed(self.client_address[0], self.connection.getsockname()[0])
        except OSError:
            return False

    def _away(self) -> bool:
        """Tailscale-en jött-e a kérés. A „tailscale serve” a gépen belülről, továbbított kérésként érkezik."""
        ip = _ip.ip_address(self.client_address[0])
        return ip in TAILSCALE_NET or (ip.is_loopback and bool(self.headers.get("X-Forwarded-For")))

    def _rights(self) -> frozenset:
        """Mihez férhet hozzá ez a kérés: a házi hálózatról mindenhez, Tailscale-en a beállítottakhoz."""
        return away_rights(self.app.st()) if self._away() else ALL_RIGHTS

    def _device_rights(self, auth, allowed):
        from .kapocs_connect import rights
        return rights(self.app.sessions().get(auth[0]), allowed)

    def _roots(self):
        return self.app.away_roots() if self._away() else self.app.roots()

    def _token(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return None

    def _send(self, code, body=b"", ctype="text/html; charset=utf-8", headers=None):
        if isinstance(body, str):
            if code != 200 and not body.startswith("<"):         # a gép válasza, nem a vágólap szövege
                body = tr(body)
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                         "img-src 'self' data:")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _redirect(self, to, headers=None):
        h = {"Location": to}
        h.update(headers or {})
        self._send(303, b"", headers=h)

    def _query(self):
        u = urlsplit(self.path)
        return u.path, {k: v[0] for k, v in parse_qs(u.query).items()}

    def _auth(self):
        """(munkamenet-kulcs, csrf) vagy None."""
        key = self.app.check_session(self._token())
        return (key, WebCompanion.csrf(key)) if key else None

    def _csrf_ok(self, auth, token=None):
        val = self.headers.get("X-CSRF", "") if token is None else token
        return secrets.compare_digest(val, auth[1])

    def _body(self, limit):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > limit:
            raise ValueError("túl nagy")
        return self.rfile.read(n) if n else b""

    # --- GET
    def do_GET(self):
        if not self._lan_only():
            return self._send(403, "Csak a helyi hálózatról vagy Tailscale-en érhető el.")
        rights = self._rights()
        if not rights:
            return self._send(403, "A Tailscale-hozzáférés ki van kapcsolva a Kapocsban.")
        path, q = self._query()
        if path == "/parositas":
            return self._send(200, page("Párosítás", login_html(q.get("pin", "")), authed=False))
        auth = self._auth()
        if not auth:
            return self._redirect("/parositas")
        rights = self._device_rights(auth, rights)
        if path == "/" and "home" not in rights:         # az első engedélyezett lap nyíljon meg
            first = next((href for href, _n, _i, right in TABS if right in rights), "")
            if first:
                return self._redirect(first)
        need = GET_RIGHTS.get(path)
        if need and need not in rights:
            return self._send(403, page("Nincs engedélyezve", nyelv.web(NOT_ALLOWED), csrf=auth[1], rights=rights))
        if path == "/":
            return self._send(200, page("Kezdőlap", dashboard_html(), "/", csrf=auth[1], rights=rights))
        if path == "/api/kartyak":
            data = self.app.cards(self._away())
            if data is None:
                return self._send(503, "A Kapocs most nem válaszol.", "text/plain; charset=utf-8")
            return self._send(200, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")
        if path == "/listak":
            return self._send(200, page("Listák", lists_html(), "/listak", csrf=auth[1], rights=rights))
        if path == "/api/listak":
            return self._lists()
        if path == "/fajlok":
            body = files_html(self.app, q.get("p", ""), self._roots(), "upload" in rights)
            return self._send(200, page("Fájlok", body, "/fajlok", csrf=auth[1], rights=rights))
        if path == "/letoltesek":
            return self._send(200, page("Letöltések", downloads_html(), "/letoltesek", csrf=auth[1], rights=rights))
        if path == "/api/letoltesek":
            return self._send(200, json.dumps(self.app.downloads(), ensure_ascii=False),
                              "application/json; charset=utf-8")
        if path == "/letoltes":
            return self._download(q.get("p", ""))
        if path == "/tavvezerlo":
            return self._send(200, page("Távirányító", remote_html(), "/tavvezerlo", csrf=auth[1], rights=rights))
        if path == "/api/vagolap":
            text = self.app.bridge.call(lambda: QApplication.clipboard().text()) or ""
            return self._send(200, text, "text/plain; charset=utf-8")
        if path == "/kilepes":
            return self._send(405, "A kijelentkezéshez POST kérés szükséges.", headers={"Allow": "POST"})
        return self._send(404, page("Nincs ilyen", "<div class=card>Nincs ilyen oldal.</div>", csrf=auth[1],
                                    rights=rights))

    def _lists(self, ops=()):
        data = self.app.lists(ops)
        if data is None:
            return self._send(503, "A Kapocs most nem válaszol.", "text/plain; charset=utf-8")
        return self._send(200, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")

    def _download(self, p):
        real = self.app.allowed(p, self._roots())
        if not real or not os.path.isfile(real):
            return self._send(404, "Nem érhető el.")
        try:
            size = os.path.getsize(real)
            f = open(real, "rb")
        except OSError:
            return self._send(403, "Nem olvasható.")
        name = os.path.basename(real)
        with f:
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{_quote(name)}")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            while True:
                chunk = f.read(256 * 1024)
                if not chunk:
                    break
                self.wfile.write(chunk)

    # --- POST / PUT
    def do_POST(self):
        if not self._lan_only():
            return self._send(403, "Csak a helyi hálózatról vagy Tailscale-en érhető el.")
        rights = self._rights()
        if not rights:
            return self._send(403, "A Tailscale-hozzáférés ki van kapcsolva a Kapocsban.")
        path, q = self._query()
        try:
            if path == "/parositas":
                form = parse_qs(self._body(4096).decode("utf-8", "ignore"))
                pin = (form.get("pin") or [""])[0].strip()
                name = (form.get("name") or ["Telefon"])[0].strip()
                token, err = self.app.try_pin(self.client_address[0], pin, name)
                if not token:
                    return self._send(200, page("Párosítás", login_html("", err), authed=False))
                return self._redirect("/", {"Set-Cookie": f"{COOKIE}={token}; Max-Age=31536000; Path=/; "
                                                          "Secure; HttpOnly; SameSite=Strict"})
            auth = self._auth()
            if not auth:
                return self._send(403, "Nincs jogosultság.")
            if path == "/kilepes":
                form = parse_qs(self._body(4096).decode("utf-8", "ignore"))
                token = self.headers.get("X-CSRF") or (form.get("csrf") or [""])[0]
                if not self._csrf_ok(auth, token):
                    return self._send(403, "Nincs jogosultság.")
                self.app.logout(auth[0])
                return self._redirect("/parositas", {"Set-Cookie": f"{COOKIE}=; Max-Age=0; Path=/; Secure; HttpOnly"})
            if not self._csrf_ok(auth):
                return self._send(403, "Nincs jogosultság.")
            rights = self._device_rights(auth, rights)
            need = POST_RIGHTS.get(path)
            if need and need not in rights:
                return self._send(403, "Ez a művelet ezen az eszközön nincs engedélyezve.")
            if path == "/api/media":
                from .kapocs_connect import media
                if getattr(self.app.ctrl, "locked", False):
                    return self._send(403, "A Kapocs zárolva van.")
                ok = media(q.get("action"))
                return self._send(200 if ok else 409, "ok" if ok else "Nincs aktív lejátszó.", "text/plain")
            if path == "/api/vagolap":
                text = self._body(1024 * 1024).decode("utf-8", "replace")
                self.app.bridge.call(lambda: QApplication.clipboard().setText(text))
                return self._send(200, "ok", "text/plain")
            if path == "/api/letoltes":
                data = json.loads(self._body(64 * 1024).decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("hibás adat")
                name, err = self.app.add_download(str(data.get("link") or ""), str(data.get("format") or "mp4"))
                return self._send(200, json.dumps(dict(name=name, error=err), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            if path == "/api/listak":
                return self._lists(read_ops(self._body(MOST_BYTES)))
            if path == "/api/zar":
                self.app.bridge.call(self.app.ctrl.lock)
                return self._send(200, "ok", "text/plain")
            if path == "/api/kepernyozar":
                subprocess.run(["loginctl", "lock-session"], capture_output=True)
                return self._send(200, "ok", "text/plain")
        except ValueError:
            return self._send(400, "Hibás kérés.")
        return self._send(404, "Nincs ilyen.")

    def do_PUT(self):
        if not self._lan_only():
            return self._send(403, "Csak a helyi hálózatról vagy Tailscale-en érhető el.")
        path, q = self._query()
        auth = self._auth()
        if not auth or not self._csrf_ok(auth) or path != "/feltoltes" or "upload" not in self._device_rights(auth, self._rights()):
            return self._send(403, "Nincs jogosultság.")
        folder = self.app.allowed(q.get("p", ""), self._roots())
        name = os.path.basename(_unquote(q.get("name", "")).replace("\\", "/")).strip()
        if not folder or not os.path.isdir(folder) or not name or name.startswith("."):
            return self._send(400, "Hibás cél.")
        try:
            n = int(self.headers.get("Content-Length") or -1)
        except ValueError:
            return self._send(400, "Hibás kérés.")
        if n < 0:
            return self._send(411, "Hiányzik a méret.")
        target = unique_path(folder, name)
        tmp = target + ".kapocs-resz"
        try:
            with open(tmp, "wb") as out:
                left = n
                while left > 0:
                    chunk = self.rfile.read(min(256 * 1024, left))
                    if not chunk:
                        raise OSError("megszakadt")
                    out.write(chunk)
                    left -= len(chunk)
            os.replace(tmp, target)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return self._send(500, "Nem sikerült menteni.")
        record_transfer("telefon", "in", os.path.basename(target), "böngésző", target)
        return self._send(200, "ok", "text/plain")


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]

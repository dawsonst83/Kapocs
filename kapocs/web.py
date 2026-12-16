"""Kapocs a telefon/tablet böngészőjében: kis, biztonságos weboldal a házi wifin.
Kezdőlap kicsiben, fájlok böngészése/letöltése/feltöltése a gép meghajtóiról, távirányító.

Biztonság: csak helyi hálózatról (privát IP), HTTPS (a Kapocs saját tanúsítványával),
párosítás PIN-kóddal (a QR-kód a gép képernyőjén tartalmazza), utána hosszú életű,
csak a lenyomatával tárolt munkamenet-süti; minden módosító kérés CSRF-tokennel."""
from .naptar import *  # noqa: F401,F403

import html as _html
import hmac as _hmac
import ipaddress as _ip
from urllib.parse import quote as _quote, unquote as _unquote
from datetime import date as _wdate, timedelta as _wtd

WEB_PORT = 53318
COOKIE = "kapocs"
SESSION_DAYS = 90                # ennyi nap használat nélkül újra párosítani kell
PIN_TOTAL_FAILS, PIN_PAUSE = 20, 900      # bármennyi eszközről összesen ennyi hiba után szünetel a párosítás (mp)


def _esc(s) -> str:
    return _html.escape(str(s), quote=True)


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def lan_url(port: int = WEB_PORT) -> str:
    return f"https://{local_ipv4() or '127.0.0.1'}:{port}"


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
        self.sig_call.connect(self._run)

    def _run(self, job):
        fn, box, ev = job
        try:
            box.append(fn())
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


class _WebServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        pass


class WebCompanion:
    def __init__(self, ctrl, data_dir):
        self.ctrl = ctrl
        self.data_dir = data_dir
        self.bridge = WebBridge(ctrl)
        self.httpd = None
        self.fails = {}                              # ip -> (db, tiltás vége)
        self.total_fails, self.pause_until = 0, 0.0  # minden cím együtt: a címét váltogató próbálkozó ellen
        self.cpu, self.net = CpuMeter(), NetMeter()
        self.lock = threading.RLock()

    # --- beállítások (szálbiztos QSettings-példány kérésenként)
    @staticmethod
    def st():
        return QSettings(APP_ID, APP_ID)

    def pin(self) -> str:
        with self.lock:
            st = self.st()
            p = str(st.value("web/pin", "") or "")
            if not re.fullmatch(r"\d{6}", p):
                p = f"{secrets.randbelow(10 ** 6):06d}"
                st.setValue("web/pin", p)
            return p

    def new_pin(self):
        with self.lock:
            self.st().setValue("web/pin", f"{secrets.randbelow(10 ** 6):06d}")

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

    def pair_url(self) -> str:
        return f"{lan_url(self.port)}/parositas?pin={self.pin()}"

    # --- indítás / leállítás
    def start(self, port=WEB_PORT):
        if self.httpd:
            return ""
        self.port = port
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
        self.httpd = srv
        threading.Thread(target=srv.serve_forever, name="kapocs-web", daemon=True).start()
        return ""

    def stop(self):
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except OSError:
                pass
            self.httpd = None

    # --- hitelesítés
    def check_session(self, token):
        if not token:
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
            n, until = self.fails.get(ip, (0, 0))
            until = max(until, self.pause_until)
            if time.time() < until:
                return None, f"Túl sok hibás próbálkozás. Várj {int(until - time.time()) + 1} mp-et."
            if not secrets.compare_digest(str(pin).encode(), self.pin().encode()):
                n += 1
                self.total_fails += 1
                if self.total_fails >= PIN_TOTAL_FAILS:
                    self.total_fails, self.pause_until = 0, time.time() + PIN_PAUSE
                self.fails[ip] = (n, time.time() + (30 * (n - 4) if n >= 5 else 0))
                return None, "Hibás PIN-kód."
            self.fails.pop(ip, None)
            self.total_fails = 0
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

    # --- adatok
    def roots(self):
        """A böngészhető helyek: Saját mappa, a mentési mappa és a sávba kitett meghajtók."""
        st = self.st()
        try:
            chosen = json.loads(str(st.value("files/drives", "[]") or "[]"))
        except ValueError:
            chosen = []
        out = [("Saját mappa", os.path.expanduser("~"))]
        sd = save_dir()
        if os.path.isdir(sd) and sd != os.path.expanduser("~"):
            out.append((f"Kapott fájlok ({short_path(sd)})", sd))
        for d in usable_drives():
            if d.key in chosen and d.key != HOME_KEY:
                out.append((d.label, d.path))
        return out

    def allowed(self, path: str):
        """A valódi útvonal, ha a böngészhető helyek valamelyikén van; különben None.
        Rejtett fájl és mappa (.ssh, .config, böngészőprofil…) kézzel beírt címmel sem érhető el:
        onnan kulcsokat lehetne elvinni, oda pedig bejelentkezéskor lefutó fájlt lehetne tenni."""
        real = os.path.realpath(path)
        for _n, r in self.roots():
            rr = os.path.realpath(r)
            if real == rr:
                return real
            base = rr.rstrip(os.sep) + os.sep
            if real.startswith(base) and not any(p.startswith(".") for p in real[len(base):].split(os.sep)):
                return real
        return None

    def status(self) -> dict:
        with self.lock:
            cpu = self.cpu.sample()
            net = self.net.sample()
        total, used, _cache = memory()
        st = self.st()
        try:
            w = json.loads(str(st.value("weather/last", "null") or "null"))
        except ValueError:
            w = None
        events = []
        try:
            cal = [event_from_json(d) for d in json.loads(str(st.value("cal/cache", "[]") or "[]"))]
        except ValueError:
            cal = []
        evs = sorted([e for e in cal if e] + local_reminders(st), key=ev_sort_key)
        today = _wdate.today()
        for e in evs:
            if ev_date(e) >= today and len(events) < 6:
                d = ev_date(e)
                lbl = "Ma" if d == today else "Holnap" if d == today + _wtd(days=1) else f"{d:%m.%d.}"
                events.append(dict(day=lbl, time="" if e.get("allday") else f"{e['start']:%H:%M}",
                                   title=e.get("title", ""), local=e.get("src") == "local"))
        drives = []
        for d in usable_drives():
            try:
                sv = os.statvfs(d.path)
            except OSError:
                continue
            if d.key == HOME_KEY or not sv.f_blocks:
                continue
            drives.append(dict(name=d.label, free=human_size(sv.f_bavail * sv.f_frsize),
                               total=human_size(sv.f_blocks * sv.f_frsize),
                               pct=round(100 * (1 - sv.f_bavail / sv.f_blocks))))
        now = datetime.now()
        return dict(
            hello=greeting(now.hour), date=f"{now:%Y.%m.%d.} · {now.isocalendar()[1]}. hét · {now:%H:%M}",
            cpu=None if cpu is None else round(cpu), cpu_temp=(lambda t: round(t) if t else None)(cpu_temp()),
            mem=f"{human_size(used)} / {human_size(total)}", mem_pct=round(100 * used / total) if total else 0,
            net=None if net is None else f"↓ {human_rate(net[0])} · ↑ {human_rate(net[1])}",
            weather=None if not w else dict(place=w.get("place"), temp=fmt_temp(w.get("temp")),
                                            desc=w.get("desc", "")),
            events=events, drives=drives)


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
.big{font-size:28px;font-weight:700}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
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


def page(title, body, active="", authed=True, csrf=""):
    tabs = [("/", "Kezdőlap", "house"), ("/fajlok", "Fájlok", "folder"), ("/tavvezerlo", "Távirányító", "radio")]
    nav = "".join(f'<a class="{"on" if active == href else ""}" href="{href}">{_svg(ic, size=16)} {t}</a>'
                  for href, t, ic in tabs) if authed else ""
    logout = (f'<form method=post action=/kilepes style="margin:0">'
              f'<input type=hidden name=csrf value="{_esc(csrf)}">'
              f'<button class=link type=submit>Kilépés</button></form>') if authed else ""
    return (f'<!doctype html><html lang="hu"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="csrf" content="{_esc(csrf)}"><title>{_esc(title)} – Kapocs</title>'
            f'<style>{CSS}</style></head><body><header>{_svg("message-circle", "#1f7fd1", 26)}'
            f'<h1>Kapocs</h1>{logout}</header>'
            f'<nav>{nav}</nav><main>{body}</main></body></html>')


JS_STATUS = """
<script>
const esc=v=>String(v??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function t(){try{const r=await fetch('/api/status');if(!r.ok)return;const s=await r.json();
const $=id=>document.getElementById(id);
$('hello').textContent=s.hello+'!';$('date').textContent=s.date;
$('cpu').textContent=(s.cpu??'–')+'%';$('cput').textContent=s.cpu_temp?s.cpu_temp+' °C':'';
$('mem').textContent=s.mem;$('memb').style.width=(Number(s.mem_pct)||0)+'%';$('net').textContent=s.net||'–';
if(s.weather){$('w').textContent=s.weather.temp;$('wd').textContent=s.weather.place+' · '+s.weather.desc}
$('ev').innerHTML=s.events.length?s.events.map(e=>`<div class=ev><b>${esc(e.day)}</b><span>${e.time?esc(e.time)+' ':''}${esc(e.title)}</span></div>`).join(''):'<span class=mut>Nincs közelgő esemény.</span>';
$('dr').innerHTML=s.drives.map(d=>`<div style="margin:8px 0"><b>${esc(d.name)}</b> <span class=mut>${esc(d.free)} szabad / ${esc(d.total)}</span><div class=bar><i style="width:${Math.max(0,Math.min(100,Number(d.pct)||0))}%"></i></div></div>`).join('');
}catch(e){}}
t();setInterval(t,3000);
</script>"""


def dashboard_html():
    return ('<div class=card><div class=big id=hello>…</div><div class=mut id=date></div></div>'
            '<div class=card><div class=mut>Időjárás</div><div class=big id=w>–</div><div class=mut id=wd></div></div>'
            '<div class=card><div class=mut>Naptár</div><div id=ev></div></div>'
            '<div class=grid><div class=card><div class=mut>Processzor <span id=cput></span></div>'
            '<div class=big id=cpu>–</div></div><div class=card><div class=mut>Memória</div>'
            '<div style="font-weight:700;margin-top:6px" id=mem>–</div><div class=bar><i id=memb style="width:0"></i>'
            '</div></div></div><div class=card><div class=mut>Hálózat</div><div style="font-weight:700" id=net>–</div>'
            '</div><div class=card><div class=mut>Tárolók</div><div id=dr></div></div>' + JS_STATUS)


JS_UPLOAD = """
<script>
const csrf=document.querySelector('meta[name=csrf]').content;
async function up(dir){const f=document.getElementById('f').files;const st=document.getElementById('st');
for(let i=0;i<f.length;i++){st.textContent=`Feltöltés: ${f[i].name} (${i+1}/${f.length})…`;
const r=await fetch('/feltoltes?p='+encodeURIComponent(dir)+'&name='+encodeURIComponent(f[i].name),
{method:'PUT',body:f[i],headers:{'X-CSRF':csrf}});if(!r.ok){st.textContent='Hiba: '+f[i].name;return}}
st.textContent='Kész!';setTimeout(()=>location.reload(),600)}
</script>"""


def files_html(app, path):
    if not path:
        rows = "".join(f'<a class=row href="/fajlok?p={_quote(p)}">{_svg("hard-drive")}'
                       f'<span class=n>{_esc(n)}</span><span class=mut>›</span></a>' for n, p in app.roots())
        return f'<div class=card>{rows}</div><p class=mut>Csak a Kapocs sávjába kitett meghajtók látszanak.</p>'
    real = app.allowed(path)
    if not real or not os.path.isdir(real):
        return '<div class="msg err">Ez a mappa nem érhető el.</div>'
    try:
        names = sorted(os.listdir(real), key=lambda n: (not os.path.isdir(os.path.join(real, n)), n.lower()))
    except OSError as e:
        return f'<div class="msg err">Nem olvasható: {_esc(e)}</div>'
    up = os.path.dirname(real)
    rows = [f'<a class=row href="/fajlok{"?p=" + _quote(up) if app.allowed(up) else ""}">'
            f'{_svg("arrow-up")}<span class=n>Vissza</span></a>']
    for n in names:
        if n.startswith("."):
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
    return (f'<div class=mut style="margin:0 4px 8px">{_esc(real)}</div>'
            f'<div class=card><label class=btn style="display:block;text-align:center">'
            f'{_svg("upload")} Feltöltés ide a telefonról<input id=f type=file multiple hidden '
            f'data-dir="{_esc(real)}" onchange="up(this.dataset.dir)"></label><div class=mut id=st style="margin-top:8px"></div></div>'
            f'<div class=card>{"".join(rows[:2000])}</div>' + JS_UPLOAD)


def remote_html(msg=""):
    return (('<div class=msg>' + _esc(msg) + '</div>' if msg else '') +
            '<div class=card><b>Vágólap</b><p class=mut>Írj vagy illessz be szöveget, és a gép vágólapjára '
            'kerül. Lent a gép vágólapján lévő szöveget látod.</p>'
            '<textarea id=t placeholder="Szöveg vagy link…"></textarea><p style="display:flex;gap:8px">'
            '<button class=pri onclick="send()">Küldés a gépre</button>'
            '<button onclick="getc()">Gép vágólapja</button></p><div id=pc class=mut></div></div>'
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
</script>""")


def login_html(pin="", err=""):
    return (('<div class="msg err">' + _esc(err) + '</div>' if err else '') +
            '<div class=card><h2 style="margin-top:0">Párosítás</h2><p class=mut>Add meg a PIN-kódot, amit a gépen, '
            'a Kapocs <b>Telefon</b> oldalán látsz (a QR-kód beolvasásakor magától kitöltődik).</p>'
            '<form method=post action=/parositas><p><input name=pin inputmode=numeric autocomplete=one-time-code '
            f'maxlength=6 placeholder="PIN-kód" value="{_esc(pin)}"></p><p><input name=name maxlength=40 '
            'placeholder="Az eszköz neve (pl. Telefonom)"></p><p><button class=pri style="width:100%">Párosítás'
            '</button></p></form></div>')


# ---------------------------------------------------------------- kéréskezelő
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
            ip = _ip.ip_address(self.client_address[0])
            return ip.is_private or ip.is_loopback or ip.is_link_local
        except ValueError:
            return False

    def _token(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return None

    def _send(self, code, body=b"", ctype="text/html; charset=utf-8", headers=None):
        if isinstance(body, str):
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
            return self._send(403, "Csak a helyi hálózatról érhető el.")
        path, q = self._query()
        if path == "/parositas":
            return self._send(200, page("Párosítás", login_html(q.get("pin", "")), authed=False))
        auth = self._auth()
        if not auth:
            return self._redirect("/parositas")
        if path == "/":
            return self._send(200, page("Kezdőlap", dashboard_html(), "/", csrf=auth[1]))
        if path == "/api/status":
            return self._send(200, json.dumps(self.app.status(), ensure_ascii=False),
                              "application/json; charset=utf-8")
        if path == "/fajlok":
            return self._send(200, page("Fájlok", files_html(self.app, q.get("p", "")), "/fajlok", csrf=auth[1]))
        if path == "/letoltes":
            return self._download(q.get("p", ""))
        if path == "/tavvezerlo":
            return self._send(200, page("Távirányító", remote_html(), "/tavvezerlo", csrf=auth[1]))
        if path == "/api/vagolap":
            text = self.app.bridge.call(lambda: QApplication.clipboard().text()) or ""
            return self._send(200, text, "text/plain; charset=utf-8")
        if path == "/kilepes":
            return self._send(405, "A kijelentkezéshez POST kérés szükséges.", headers={"Allow": "POST"})
        return self._send(404, page("Nincs ilyen", "<div class=card>Nincs ilyen oldal.</div>", csrf=auth[1]))

    def _download(self, p):
        real = self.app.allowed(p)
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
            return self._send(403, "Csak a helyi hálózatról érhető el.")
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
            if path == "/api/vagolap":
                text = self._body(1024 * 1024).decode("utf-8", "replace")
                self.app.bridge.call(lambda: QApplication.clipboard().setText(text))
                return self._send(200, "ok", "text/plain")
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
            return self._send(403, "Csak a helyi hálózatról érhető el.")
        path, q = self._query()
        auth = self._auth()
        if not auth or not self._csrf_ok(auth) or path != "/feltoltes":
            return self._send(403, "Nincs jogosultság.")
        folder = self.app.allowed(q.get("p", ""))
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

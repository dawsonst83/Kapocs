"""LocalSend v2 protokoll (Qt-felület nélkül): eszközkeresés, küldés, fogadás."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .messenger import *  # noqa: F401,F403
from .sajat_fajlok import Feed

import ipaddress

# ================================================================ LocalSend – protokoll (Qt nélkül)
# Leírás: https://github.com/localsend/protocol  (v2)
LS_PORT = 53317
LS_GROUP = "224.0.0.167"
LS_VERSION = "2.1"
LS_API = "/api/localsend/v2"
LS_CHUNK = 256 * 1024
LS_ACCEPT_TIMEOUT = 60          # ennyi mp-ig vár a felhasználó döntésére


class _Abort(Exception):
    pass


def safe_parts(name):
    """A küldő által megadott fájlnévből biztonságos útvonal-darabok (nincs '..', nincs abszolút út).
    A legfelső név nem lehet rejtett; egy fogadott mappán belül a .gitignore és társai megmaradnak."""
    parts = []
    for p in re.split(r"[\\/]+", str(name or "")):
        p = re.sub(r"[\x00-\x1f]", "", p).strip()
        if p in ("", ".", ".."):
            continue
        parts.append(p[:200])
    if parts:
        parts[0] = visible_name(parts[0])
    return parts or None


def ensure_cert(directory: str):
    """Saját, önaláírt tanúsítvány a HTTPS-hez (egyszer jön létre). (cert, kulcs, ujjlenyomat) vagy None."""
    crt = os.path.join(directory, "cert.pem")
    key = os.path.join(directory, "key.pem")
    try:
        if not (os.path.exists(crt) and os.path.exists(key)):
            if not shutil.which("openssl"):
                return None
            os.makedirs(directory, mode=0o700, exist_ok=True)
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                            "-keyout", key, "-out", crt, "-days", "3650",
                            "-subj", "/CN=Kapocs"],
                           check=True, capture_output=True, timeout=60)
            os.chmod(key, 0o600)
        with open(crt, encoding="ascii") as f:
            der = ssl.PEM_cert_to_DER_cert(f.read())
        return crt, key, hashlib.sha256(der).hexdigest().upper()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def local_ipv4():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))     # nem küld semmit, csak útvonalat választ
        ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None
    finally:
        s.close()


class LSDevice:
    def __init__(self, info: dict, ip: str):
        info = info if isinstance(info, dict) else {}
        self.ip = ip
        self.alias = str(info.get("alias") or ip)[:80]
        self.version = str(info.get("version") or "")
        self.model = str(info.get("deviceModel") or "")[:80]
        self.type = str(info.get("deviceType") or "desktop")
        self.fingerprint = str(info.get("fingerprint") or ip)
        try:
            self.port = int(info.get("port") or LS_PORT)
        except (TypeError, ValueError):
            self.port = LS_PORT
        proto = info.get("protocol")
        self.protocol = proto if proto in ("http", "https") else "https"
        self.last_seen = time.time()
        self.impostor = False           # más tanúsítványt mutatott, mint amit bejelentett

    def describe(self) -> str:
        kind = {"mobile": "telefon", "desktop": "számítógép", "web": "böngésző",
                "headless": "eszköz", "server": "szerver"}.get(self.type, "eszköz")
        return f"{self.model or kind}  •  {self.ip}"


class _PinnedHTTPS(http.client.HTTPSConnection):
    """Csak azzal az eszközzel beszél, amelyik a bejelentett ujjlenyomatú tanúsítványt mutatja fel."""
    def __init__(self, dev, timeout, context):
        super().__init__(dev.ip, dev.port, timeout=timeout, context=context)
        self.dev = dev

    def connect(self):
        super().connect()
        wanted = str(self.dev.fingerprint).upper()
        if not re.fullmatch(r"[0-9A-F]{64}", wanted):      # a keresés még nem tudja, ki van ott
            return
        der = self.sock.getpeercert(binary_form=True) or b""
        self.dev.impostor = not secrets.compare_digest(hashlib.sha256(der).hexdigest().upper(), wanted)
        if self.dev.impostor:
            self.close()
            raise ssl.SSLError("az eszköz tanúsítványa nem egyezik az ujjlenyomatával")


def ls_connection(dev: LSDevice, timeout: float):
    if dev.protocol == "https":
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE          # a LocalSend önaláírt tanúsítványokat használ
        return _PinnedHTTPS(dev, timeout, ctx)
    return http.client.HTTPConnection(dev.ip, dev.port, timeout=timeout)


def ls_http_json(dev, method, path, obj=None, timeout=5.0):
    """Egy JSON kérés; (státusz, válasz-JSON) vagy (None, None), ha nem érhető el."""
    conn = ls_connection(dev, timeout)
    try:
        body = json.dumps(obj).encode() if obj is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        data = resp.read(2 * 1024 * 1024)
        try:
            parsed = json.loads(data.decode("utf-8")) if data else None
        except (ValueError, UnicodeDecodeError):
            parsed = None
        return resp.status, parsed
    except (OSError, http.client.HTTPException, ssl.SSLError):
        return None, None
    finally:
        conn.close()


def _file_item(full: str, name: str) -> dict:
    st = os.stat(full)
    return dict(name=name, size=st.st_size,
                type=mimetypes.guess_type(full)[0] or "application/octet-stream",
                open=lambda full=full: open(full, "rb"),
                metadata={"modified": datetime.fromtimestamp(st.st_mtime, timezone.utc)
                          .isoformat().replace("+00:00", "Z")})


def ls_items_from_paths(paths) -> list:
    """Fájlok és mappák listájából küldhető elemek; a mappák a relatív útvonalukkal mennek."""
    items = []
    for p in paths:
        p = os.path.abspath(p)
        if os.path.isdir(p):
            base = os.path.basename(os.path.normpath(p)) or "mappa"
            for root, dirs, files in os.walk(p):
                dirs.sort()
                for fn in sorted(files):
                    full = os.path.join(root, fn)
                    if os.path.isfile(full):
                        rel = os.path.relpath(full, p).replace(os.sep, "/")
                        items.append(_file_item(full, f"{base}/{rel}"))
        elif os.path.isfile(p):
            items.append(_file_item(p, os.path.basename(p)))
    return items


def ls_text_item(text: str) -> dict:
    data = text.encode("utf-8")
    return dict(name=f"{uuid.uuid4().hex[:8]}.txt", size=len(data), type="text/plain",
                preview=text, open=lambda: io.BytesIO(data))


class LSRequest:
    """Bejövő küldési kérés, amiről a felhasználó dönt."""
    def __init__(self, sender: LSDevice, items: list):
        self.sender, self.items = sender, items
        self.total = sum(i["size"] for i in items)
        self.accepted = False
        self.trust = False              # a felhasználó bepipálta: „mindig fogadd el”
        self.moved = False              # megbízható eszköznek mondja magát, de új címről jött
        self.verified = False           # a küldő tanúsítványa egyezik az ujjlenyomatával
        self.event = threading.Event()


class LSSession:
    def __init__(self, sid, ip, sender, items, tmp):
        self.sid, self.ip, self.sender, self.tmp = sid, ip, sender, tmp
        self.items = {i["key"]: i for i in items}
        self.tokens = {}
        self.total = sum(i["size"] for i in items)
        self.done = set()
        self.done_bytes = {}
        self.results = []
        self.top_map = {}
        self.activity = time.time()
        self.started = time.time()
        self.last_emit = 0.0
        self.closed = False
        self.cancelled = False

    def received(self) -> int:
        return sum(self.done_bytes.values())


def local_peer(ip: str) -> bool:
    """Helyi hálózatról jön-e a kapcsolat (az internetről érkezőt a fogadás szóba sem állja)."""
    try:
        return not ipaddress.ip_address(ip).is_global
    except ValueError:
        return False


class _LSServer(LimitedServer):
    def verify_request(self, request, client_address):
        return local_peer(client_address[0])


class _LSHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Kapocs"

    def setup(self):
        self.request.settimeout(60)
        if isinstance(self.request, ssl.SSLSocket):
            self.request.do_handshake()
        super().setup()

    def log_message(self, *args):
        pass

    def _reply(self, code, obj=None):
        body = json.dumps(obj).encode() if obj is not None else b""
        self.send_response(code)
        if obj is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json_body(self, limit):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > limit:
            raise ValueError("túl nagy kérés")
        return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

    def do_GET(self):
        path = urlsplit(self.path).path.rstrip("/")
        if path.endswith("/info") and "/api/localsend/" in path:
            self._reply(200, self.server.core.info(full=False))
        else:
            self._reply(404)

    def do_POST(self):
        core = self.server.core
        u = urlsplit(self.path)
        path = u.path.rstrip("/")
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        ip = self.client_address[0]
        try:
            if path.endswith("/register") and "/api/localsend/" in path:
                core._add_device(self._json_body(64 * 1024), ip)
                self._reply(200, core.info(full=False))
            elif path == LS_API + "/prepare-upload":
                code, obj = core._prepare(self._json_body(4 * 1024 * 1024), ip, q.get("pin"))
                self._reply(code, obj)
            elif path == LS_API + "/upload":
                code = core._upload(self, q, ip)
                if code != 200:
                    self.close_connection = True
                self._reply(code)
            elif path == LS_API + "/cancel":
                core._cancel_remote(q.get("sessionId"), ip)
                self._reply(200)
            elif core.lists is not None and path == "/api/kapocs/lista":        # közös bevásárlólista (kozos_lista.py)
                self._reply(*core.lists.answer(core, self._json_body(1024 * 1024), ip))
            elif core.lists is not None and path == "/api/kapocs/lista/tole":
                self._reply(*core.lists.mine(self._json_body(4096)))
            else:
                self._reply(404)
        except (ValueError, KeyError, TypeError, AttributeError):
            self.close_connection = True
            self._reply(400)


class LocalSendCore:
    """LocalSend v2 kompatibilis küldő/fogadó. A felület felé az `events` objektumon
    keresztül jelez (device, devices_cleared, status, incoming, text, recv_started,
    recv_progress, recv_done, scan_done); ezek másik szálról hívódnak."""

    def __init__(self, alias, download_dir, data_dir, events, port=LS_PORT,
                 multicast=True, force_http=False):
        self.alias = alias
        self.download_dir = download_dir
        self.data_dir = data_dir
        self.ev = events
        self.port = port
        self.multicast = multicast
        self.force_http = force_http
        self.devices = {}
        self.lock = threading.RLock()
        self.session = None
        self.pending = False
        self.running = False
        self.httpd = None
        self.udp = None
        self.protocol = "http"
        self.fingerprint = uuid.uuid4().hex
        self.server_ok = False
        self.policy = {}
        self.deny_unknown = False
        self.trusted = set()            # megbízható eszközök ujjlenyomatai (nagybetűvel)
        self.trusted_ips = {}           # ujjlenyomat → a cím, ahonnan jóváhagytad
        self.lists = None               # a közös bevásárlólista (kozos_lista.py)

    # --- adatok rólunk
    def info(self, full=True) -> dict:
        d = dict(alias=self.alias, version=LS_VERSION, deviceModel="Linux",
                 deviceType="desktop", fingerprint=self.fingerprint, download=False)
        if full:
            d.update(port=self.port, protocol=self.protocol)
        return d

    # --- indítás / leállítás
    def start(self):
        self.running = True
        cert = None if self.force_http else ensure_cert(os.path.join(self.data_dir, "localsend"))
        if not cert and not self.force_http:
            self.running = False
            self.ev.status("A titkosított fájlfogadás nem indult el: nincs használható tanúsítvány.")
            return
        if cert:
            self.protocol, self.fingerprint = "https", cert[2]
        srv = None
        try:
            ctx = None
            if cert:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(cert[0], cert[1])
            srv = _LSServer(("0.0.0.0", self.port), _LSHandler)
            if self.port == 0:
                self.port = srv.server_address[1]  # az operációs rendszer által kiosztott port
            srv.core = self
            if ctx is not None:
                srv.socket = ctx.wrap_socket(srv.socket, server_side=True,
                                             do_handshake_on_connect=False)
            self.httpd = srv
            threading.Thread(target=srv.serve_forever, name="ls-http", daemon=True).start()
            self.server_ok = True
            self.ev.status("Fogadásra kész" + (" (titkosított kapcsolat)" if cert else ""))
        except OSError as e:
            if srv is not None:
                srv.server_close()
            self.server_ok = self.running = False
            busy = getattr(e, "errno", None) == 98
            self.ev.status("⚠ Az 53317-es port foglalt – fut a LocalSend program is? "
                           "Amíg az fut, ide nem érkezhet fájl." if busy
                           else f"⚠ A fogadás nem indult el: {e}")
            return
        if self.multicast:
            threading.Thread(target=self._udp_loop, name="ls-udp", daemon=True).start()
            self.announce()

    def stop(self):
        self.running = False
        s = self.session
        if s:
            s.cancelled = True
            self._close_session(s, False, "A program leállt.")
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except OSError:
                pass
            self.httpd = None
        if self.udp:
            try:
                self.udp.close()
            except OSError:
                pass
            self.udp = None

    # --- eszközkeresés
    def _add_device(self, info, ip):
        if not isinstance(info, dict) or info.get("fingerprint") == self.fingerprint:
            return None
        dev = LSDevice(info, ip)
        with self.lock:
            self.devices[dev.fingerprint] = dev
        self.ev.device(dev)
        return dev

    def _udp_loop(self):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            sock.bind(("", LS_PORT))
            mreq = struct.pack("4s4s", socket.inet_aton(LS_GROUP), socket.inet_aton("0.0.0.0"))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
            sock.settimeout(1.0)
        except OSError as e:
            self.ev.status(f"⚠ Az automatikus eszközkeresés nem indult el ({e}). "
                           "A „Keresés újra” gomb a hálózat végigpróbálásával még működhet.")
            return
        self.udp = sock
        while self.running:
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                msg = json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            dev = self._add_device(msg, addr[0])
            if dev and (msg.get("announce") or msg.get("announcement")):
                threading.Thread(target=self._answer, args=(dev,), daemon=True).start()

    def _answer(self, dev):
        st, _ = ls_http_json(dev, "POST", LS_API + "/register", self.info(), timeout=3)
        if st is None:
            self._send_udp(False)

    def _send_udp(self, announce: bool):
        msg = dict(self.info(), announce=announce, announcement=announce)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            s.sendto(json.dumps(msg).encode(), (LS_GROUP, LS_PORT))
        except OSError:
            pass
        finally:
            s.close()

    def announce(self):
        def run():
            for delay in (0, 0.6, 2.0):
                time.sleep(delay)
                if not self.running:
                    return
                self._send_udp(True)
        threading.Thread(target=run, daemon=True).start()

    def refresh(self):
        """Lista törlése, újra bejelentkezés; ha 3 mp alatt senki sem jelentkezik, végigpróbálja a hálózatot."""
        with self.lock:
            self.devices.clear()
        self.ev.devices_cleared()
        if self.multicast:
            self.announce()

        def later():
            time.sleep(3 if self.multicast else 0)
            if self.running and not self.devices:
                self._scan()
            self.ev.scan_done()
        threading.Thread(target=later, daemon=True).start()

    def _scan(self):
        ip = local_ipv4()
        if not ip:
            return
        base = ip.rsplit(".", 1)[0]
        targets = [f"{base}.{i}" for i in range(1, 255) if f"{base}.{i}" != ip]

        def probe(target):
            for proto in ("https", "http"):
                if not self.running:
                    return
                dev = LSDevice({"protocol": proto, "port": LS_PORT}, target)
                st, obj = ls_http_json(dev, "POST", LS_API + "/register", self.info(), timeout=1.5)
                if st == 200 and isinstance(obj, dict):
                    self._add_device(dict(obj, protocol=proto, port=LS_PORT), target)
                    return
                if st is not None:
                    return
        with ThreadPoolExecutor(max_workers=48) as ex:
            list(ex.map(probe, targets))

    # --- fogadás
    def _verify_sender(self, sender: LSDevice, ip: str) -> bool:
        """Visszakapcsolódik a küldő saját HTTPS-szerverére (arra az IP-re, ahonnan a kérés
        jött), és megnézi, hogy a tanúsítványa tényleg a bemondott ujjlenyomatú-e.
        Így egy másik eszköz nem adhatja ki magát a te telefonodnak."""
        fp = str(sender.fingerprint or "").upper()
        if sender.protocol != "https" or not re.fullmatch(r"[0-9A-F]{64}", fp):
            return False
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            with socket.create_connection((ip, sender.port), timeout=3) as raw:
                with ctx.wrap_socket(raw) as tls:
                    der = tls.getpeercert(binary_form=True)
        except (OSError, ssl.SSLError):
            return False
        return bool(der) and secrets.compare_digest(hashlib.sha256(der).hexdigest().upper(), fp)

    def is_trusted(self, sender, ip) -> bool:
        """Kérdés nélkül elfogadható-e. A tanúsítvány önmagában kevés: egy köztes gép a valódi telefonhoz
        továbbítva is felmutathatná, ezért új címről egyszer újra kérdezünk."""
        fp = str(sender.fingerprint).upper()
        return fp in self.trusted and self.trusted_ips.get(fp) == ip and self.policy.get(fp, "auto") == "auto"

    def _prepare(self, body, ip, pin):
        info = body.get("info") or {}
        files = body.get("files")
        if not isinstance(files, dict) or not files:
            return 400, None
        sender = self._add_device(info, ip) or LSDevice(info, ip)
        fp = str(sender.fingerprint).upper()
        if self.policy.get(fp) == "deny" or (self.deny_unknown and
                (fp not in self.trusted or self.trusted_ips.get(fp) != ip or not self._verify_sender(sender, ip))):
            from .biztonsag import event
            event("LocalSend-kérés letiltva")
            return 403, None
        with self.lock:
            s = self.session
            if self.pending:
                return 409, None
            if s and not s.closed:
                if time.time() - s.activity < 300:
                    return 409, None
                self._close_session(s, False, "Megszakadt (időtúllépés).")
            self.pending = True
        try:
            items = []
            for key, f in files.items():
                if not isinstance(f, dict):
                    return 400, None
                size = int(f.get("size") or 0)
                if size < 0:
                    return 400, None
                parts = safe_parts(f.get("fileName")) or [f"fajl-{len(items) + 1}"]
                items.append(dict(key=str(key), name="/".join(parts), parts=parts, size=size,
                                  type=str(f.get("fileType") or ""), preview=f.get("preview"),
                                  sha256=f.get("sha256"), metadata=f.get("metadata")))
            # Szöveges üzenet: a tartalma a preview-ban jön, fájlt nem kell átvinni.
            if (len(items) == 1 and items[0]["type"].startswith("text/")
                    and isinstance(items[0]["preview"], str) and items[0]["preview"]):
                trusted = self.is_trusted(sender, ip) and self._verify_sender(sender, ip)
                self.ev.text(sender, items[0]["preview"], trusted)
                return 204, None
            req = LSRequest(sender, items)
            req.verified = self._verify_sender(sender, ip)
            auto = req.verified and self.is_trusted(sender, ip)
            req.moved = fp in self.trusted and self.trusted_ips.get(fp) != ip
            if not auto and not self.ev.incoming(req):
                return 403, None
            if req.trust and req.verified:
                self.trusted.add(str(sender.fingerprint).upper())
                self.trusted_ips[str(sender.fingerprint).upper()] = ip
                self.ev.trust_added(sender)
            try:
                os.makedirs(self.download_dir, exist_ok=True)
                tmp = tempfile.mkdtemp(prefix=".kapocs-kozeli-", dir=self.download_dir)
            except OSError:
                return 500, None
            s = LSSession(uuid.uuid4().hex, ip, sender, items, tmp)
            s.tokens = {i["key"]: secrets.token_hex(16) for i in items}
            with self.lock:
                self.session = s
        finally:
            with self.lock:
                self.pending = False
        self.ev.recv_started(s)
        return 200, {"sessionId": s.sid, "files": s.tokens}

    def _body_chunks(self, handler, length):
        if length is not None:
            left = length
            while left > 0:
                chunk = handler.rfile.read(min(LS_CHUNK, left))
                if not chunk:
                    raise _Abort()
                left -= len(chunk)
                yield chunk
            return
        # Transfer-Encoding: chunked
        while True:
            line = handler.rfile.readline(1024)
            if not line:
                raise _Abort()
            n = int(line.split(b";")[0].strip() or b"0", 16)
            if n == 0:
                handler.rfile.readline(1024)
                return
            left = n
            while left > 0:
                chunk = handler.rfile.read(min(LS_CHUNK, left))
                if not chunk:
                    raise _Abort()
                left -= len(chunk)
                yield chunk
            handler.rfile.readline(1024)

    def _upload(self, handler, q, ip):
        sid, fid, tok = q.get("sessionId"), q.get("fileId"), q.get("token")
        if not (sid and fid and tok):
            return 400
        with self.lock:
            s = self.session
        if not s or s.closed:
            return 403
        if s.sid != sid:
            return 409
        if s.ip != ip or s.tokens.get(fid) != tok or fid in s.done or fid not in s.items:
            return 403
        item = s.items[fid]
        cl = handler.headers.get("Content-Length")
        if cl is None and "chunked" not in (handler.headers.get("Transfer-Encoding") or "").lower():
            return 400
        length = int(cl) if cl is not None else None
        if length is not None and length > item["size"]:
            return 400                             # több, mint amennyit elfogadtak
        part = os.path.join(s.tmp, "resz-" + uuid.uuid4().hex)
        h = hashlib.sha256() if item.get("sha256") else None
        written = 0
        try:
            with open(part, "wb") as out:
                for chunk in self._body_chunks(handler, length):
                    if s.cancelled or s.closed or not self.running:
                        raise _Abort()
                    if written + len(chunk) > item["size"]:
                        raise _Abort()             # a bejelentett méretnél több jönne: betelhetne a lemez
                    out.write(chunk)
                    if h:
                        h.update(chunk)
                    written += len(chunk)
                    s.done_bytes[fid] = written
                    now = time.time()
                    s.activity = now
                    if now - s.last_emit > 0.2:
                        s.last_emit = now
                        self.ev.recv_progress(s)
        except (_Abort, OSError, ValueError):
            try:
                os.remove(part)
            except OSError:
                pass
            return 500
        if length is not None and written != length:
            os.remove(part)
            return 400
        if h and h.hexdigest().lower() != str(item["sha256"]).lower():
            os.remove(part)
            return 422
        try:
            final = self._place(s, item, part)
        except OSError:
            return 500
        with self.lock:
            s.done.add(fid)
            s.results.append(final)
            complete = len(s.done) == len(s.items)
        self.ev.recv_progress(s)
        if complete:
            self._close_session(s, True, "")
        return 200

    def _place(self, s, item, part):
        parts = item["parts"]
        top = parts[0]
        with self.lock:
            if top not in s.top_map:
                s.top_map[top] = os.path.basename(unique_path(self.download_dir, top))
            name = s.top_map[top]
        final = os.path.join(self.download_dir, name, *parts[1:])
        os.makedirs(os.path.dirname(final), exist_ok=True)
        if os.path.lexists(final):
            final = unique_path(os.path.dirname(final), os.path.basename(final))
        os.replace(part, final)
        mod = (item.get("metadata") or {}).get("modified") if isinstance(item.get("metadata"), dict) else None
        if mod:
            try:
                ts = datetime.fromisoformat(str(mod).replace("Z", "+00:00")).timestamp()
                os.utime(final, (ts, ts))
            except (ValueError, OSError, OverflowError):
                pass
        return final

    def _close_session(self, s, ok, msg):
        with self.lock:
            if s.closed:
                return
            s.closed = True
            if self.session is s:
                self.session = None
        shutil.rmtree(s.tmp, ignore_errors=True)
        self.ev.recv_done(s, ok, msg)

    def _cancel_remote(self, sid, ip):
        s = self.session
        if s and s.sid == sid and s.ip == ip:
            s.cancelled = True
            self._close_session(s, False, "A küldő megszakította.")

    def cancel_incoming(self):
        s = self.session
        if s:
            s.cancelled = True
            self._close_session(s, False, "Megszakítottad.")


class LSSendJob:
    """Küldés egy eszközre. Az `events` objektum: state(str), progress(kész, összes),
    finished(ok, üzenet), need_pin(ismét) -> str|None. Másik szálon fut."""

    def __init__(self, core: LocalSendCore, dev: LSDevice, items: list, events):
        self.core, self.dev, self.items, self.ev = core, dev, items, events
        self.cancelled = False
        self.sid = None
        self._conn = None
        self.total = sum(i["size"] for i in items)

    def start(self):
        threading.Thread(target=self._run, name="ls-send", daemon=True).start()

    def cancel(self):
        self.cancelled = True
        conn = self._conn
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass

    def _send_cancel(self):
        if self.sid:
            ls_http_json(self.dev, "POST", f"{LS_API}/cancel?sessionId={quote(self.sid)}", timeout=3)

    def _run(self):
        try:
            ok, msg = self._do()
        except _Abort:
            self._send_cancel()
            ok, msg = False, "Megszakítva."
        except (OSError, http.client.HTTPException, ssl.SSLError) as e:
            if self.cancelled:
                self._send_cancel()
                ok, msg = False, "Megszakítva."
            else:
                ok, msg = False, ("A másik eszközön megszakították az átvitelt, "
                                  "vagy megszakadt a kapcsolat.")
        except Exception as e:                       # váratlan hiba se fagyassza le a kártyát
            ok, msg = False, f"Hiba: {e}"
        self.ev.finished(ok, msg)

    def _do(self):
        files, by_id = {}, {}
        for it in self.items:
            fid = uuid.uuid4().hex
            by_id[fid] = it
            files[fid] = {"id": fid, "fileName": it["name"], "size": it["size"],
                          "fileType": it["type"], "sha256": None,
                          "preview": it.get("preview"), "metadata": it.get("metadata")}
        self.ev.state("Várakozás, hogy a másik eszközön elfogadják…")
        pin, asked = None, False
        while True:
            if self.cancelled:
                raise _Abort()
            q = f"?pin={quote(pin)}" if pin else ""
            st, obj = ls_http_json(self.dev, "POST", LS_API + "/prepare-upload" + q,
                                   {"info": self.core.info(), "files": files},
                                   timeout=LS_ACCEPT_TIMEOUT + 60)
            if self.cancelled:
                raise _Abort()
            if st == 401:
                pin = self.ev.need_pin(asked)
                asked = True
                if not pin:
                    return False, "Mégse (PIN-kód kellett volna)."
                continue
            break
        if st is None and self.dev.impostor:
            return False, ("Nem küldtem el: ezen a címen nem az az eszköz válaszol, amelyik bejelentkezett. "
                           "Nyomd meg a „Keresés újra” gombot. Ha idegen hálózaton vagy, ne küldj semmit.")
        if st is None:
            return False, "Az eszköz nem érhető el. Ugyanazon a wifin vagytok, és nyitva van rajta a LocalSend?"
        if st == 204:
            self.ev.progress(self.total, self.total)
            return True, "Kész – a másik eszköz megkapta."
        if st == 403:
            return False, "A másik eszközön elutasították."
        if st == 409:
            return False, "A másik eszköz épp egy másik átvitellel foglalt. Próbáld újra kicsit később."
        if st == 429:
            return False, "Túl sok próbálkozás. Várj egy kicsit."
        if st != 200 or not isinstance(obj, dict):
            return False, f"A másik eszköz hibát jelzett ({st})."
        self.sid = str(obj.get("sessionId") or "")
        tokens = obj.get("files") or {}
        if not tokens:
            self.ev.progress(self.total, self.total)
            return True, "Kész."
        done, last = 0, 0.0
        for fid, tok in tokens.items():
            it = by_id.get(fid)
            if it is None:
                continue
            self.ev.state(f"Küldés: {it['name']}")
            path = (f"{LS_API}/upload?sessionId={quote(self.sid)}&fileId={quote(fid)}"
                    f"&token={quote(str(tok))}")
            conn = ls_connection(self.dev, timeout=60)
            self._conn = conn
            try:
                conn.putrequest("POST", path)
                conn.putheader("Content-Type", "application/octet-stream")
                conn.putheader("Content-Length", str(it["size"]))
                conn.endheaders()
                left = it["size"]
                with Feed(it["open"], LS_CHUNK) as f:                # egy megakadt NAS ne állítsa meg az ablakot
                    while left > 0:
                        if self.cancelled:
                            raise _Abort()
                        chunk = f.read(lambda: self.cancelled)[:left]
                        if self.cancelled:
                            raise _Abort()
                        if not chunk:
                            raise OSError("a fájl rövidebb lett küldés közben")
                        conn.send(chunk)
                        left -= len(chunk)
                        done += len(chunk)
                        now = time.time()
                        if now - last > 0.2:
                            last = now
                            self.ev.progress(done, self.total)
                resp = conn.getresponse()
                resp.read()
                status = resp.status
            finally:
                conn.close()
                self._conn = None
            if status != 200:
                return False, f"A másik eszköz hibát jelzett ({status})."
        self.ev.progress(self.total, self.total)
        return True, "Kész – a másik eszköz megkapta."


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]

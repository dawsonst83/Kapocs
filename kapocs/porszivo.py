"""Robotporszívó a Xiaomi felhőjén át (pl. Xiaomi Robot Vacuum X20+, xiaomi.vacuum.c102gl).

Ennek a típusnak nincs helyi hálózati vezérlése: minden a Xiaomi felhőjén megy, ugyanúgy, mint a
Xiaomi Home appban. Ez nem hivatalos csatorna – ha a Xiaomi megváltoztatja, átmenetileg leállhat.

  • Bejelentkezés: a Xiaomi-fiókkal (account.xiaomi.com). A jelszót a Kapocs nem menti el, csak a
    belépés után kapott kulcsot (serviceToken, ssecurity) – a DATA_DIR/porszivo.json fájlban, amit
    csak a tulajdonos olvashat. Ha a Xiaomi ellenőrzést kér (kétlépcsős azonosítás vagy képes kód),
    a Kapocs szól.
  • A kérések RC4-gyel titkosítva és aláírva mennek (MIOT-ENCRYPT-ALGORITHM: ENCRYPT-RC4).
  • Hogy melyik szolgáltatás / tulajdonság / művelet mit jelent, a típus nyilvános leírásából
    (miot-spec.org) derül ki; ezt a Kapocs egyszer letölti és elmenti.
Qt nélküli modul.
"""
import base64
import hashlib
import http.cookiejar
import json
import os
import random
import re
import string
import time
import urllib.error
import urllib.parse
import urllib.request

from .common import DATA_DIR
from .nyelv import tr

STORE = os.path.join(DATA_DIR, "porszivo.json")
SPEC_DIR = os.path.join(DATA_DIR, "miot-spec")
ACCOUNT = "https://account.xiaomi.com"
SPEC_API = "https://miot-spec.org/miot-spec-v2"
REGIONS = (("de", "Európa"), ("cn", "Kína"), ("us", "USA"), ("sg", "Szingapúr"), ("ru", "Oroszország"),
           ("i2", "India"))
HTTP_TIMEOUT = 20
SPEC_LIST_TIMEOUT = 60                  # a teljes típuslista nagy (egyszer, az első beállításkor tölti le)
ROOM_MODE_DEFAULT = 18                  # Dreame: a start-clean módja szobatakarításnál (19: zóna)

# a porszívó állapota (a leírás angol neveiből) magyarul
STATUS_HU = {
    "sweeping": "Takarít", "cleaning": "Takarít", "mopping": "Felmos", "sweeping and mopping": "Takarít és felmos",
    "idle": "Áll", "paused": "Szünetel", "pause": "Szünetel", "error": "Hiba", "go charging": "Megy a dokkolóba",
    "charging": "Tölt", "charging completed": "Feltöltve", "charged": "Feltöltve", "fully charged": "Feltöltve",
    "sleep": "Alszik", "sleeping": "Alszik", "remote control": "Távirányítás", "building map": "Térképet készít",
    "mapping": "Térképet készít", "washing": "Mossa a mopot", "drying": "Szárít", "returning": "Megy a dokkolóba",
    "go washing": "Megy mosni", "dust collecting": "Port ürít", "emptying": "Port ürít", "upgrading": "Frissít",
    "station cleaning": "Az állomás tisztít", "not charging": "Nem tölt", "no charge": "Nem tölt",
}


class XiaomiError(Exception):
    """Érthető (magyar) hibaüzenettel."""


class NeedVerification(XiaomiError):
    """A Xiaomi kétlépcsős azonosítást kér: a linket böngészőben kell megnyitni és jóváhagyni."""

    def __init__(self, url):
        super().__init__("A Xiaomi ellenőrzést kér (kétlépcsős azonosítás).")
        self.url = url


class NeedCaptcha(XiaomiError):
    """A Xiaomi képes kódot kér: a képen lévő karaktereket be kell írni."""

    def __init__(self, image: bytes):
        super().__init__("A Xiaomi ellenőrző kódot kér (kép).")
        self.image = image


# ---------------------------------------------------------------- titkosítás (RC4, aláírás)
def rc4(key: bytes, data: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    i = j = 0
    out = bytearray()
    for b in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        out.append(b ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def _rc4_1024(key_b64: str, data: bytes) -> bytes:
    """RC4, az első 1024 bájt eldobásával (ahogy a Xiaomi használja)."""
    return rc4(base64.b64decode(key_b64), bytes(1024) + data)[1024:]


def encrypt_rc4(key_b64: str, text: str) -> str:
    return base64.b64encode(_rc4_1024(key_b64, text.encode("utf-8"))).decode()


def decrypt_rc4(key_b64: str, payload: str) -> bytes:
    return _rc4_1024(key_b64, base64.b64decode(payload))


def make_nonce(millis: int = None, rnd: bytes = None) -> str:
    millis = int(time.time() * 1000) if millis is None else millis
    return base64.b64encode((rnd or os.urandom(8)) + (millis // 60000).to_bytes(4, "big")).decode()


def signed_nonce(ssecurity: str, nonce: str) -> str:
    return base64.b64encode(hashlib.sha256(base64.b64decode(ssecurity) + base64.b64decode(nonce)).digest()).decode()


def enc_signature(url: str, method: str, snonce: str, params: dict) -> str:
    path = url.split("com", 1)[1].replace("/app/", "/")
    parts = [method.upper(), path] + [f"{k}={v}" for k, v in params.items()] + [snonce]
    return base64.b64encode(hashlib.sha1("&".join(parts).encode("utf-8")).digest()).decode()


def enc_params(url: str, method: str, snonce: str, nonce: str, params: dict, ssecurity: str) -> dict:
    p = dict(params)
    p["rc4_hash__"] = enc_signature(url, method, snonce, p)
    p = {k: encrypt_rc4(snonce, str(v)) for k, v in p.items()}
    p["signature"] = enc_signature(url, method, snonce, p)
    p["ssecurity"] = ssecurity
    p["_nonce"] = nonce
    return p


def api_base(region: str) -> str:
    return "https://" + ("" if region == "cn" else region + ".") + "api.io.mi.com/app"


def _json_text(text: str) -> dict:
    try:
        d = json.loads(str(text or "").replace("&&&START&&&", "", 1))
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _rand(n, chars=string.ascii_letters + string.digits):
    return "".join(random.choice(chars) for _ in range(n))


# ---------------------------------------------------------------- HTTP (cserélhető a próbákhoz)
class Http:
    """Egyszerű HTTP-kliens sütikkel (urllib)."""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar),
                                                  _NoRedirect())

    def set_cookie(self, name, value, domain):
        c = http.cookiejar.Cookie(0, name, value, None, False, "." + domain, True, True, "/", True, False,
                                  None, False, None, None, {})
        self.jar.set_cookie(c)

    def cookie(self, name) -> str:
        return next((c.value for c in self.jar if c.name == name), "")

    last_headers = {}

    def cookies(self, name) -> list:
        return [c.value for c in self.jar if c.name == name]

    def request(self, method, url, params=None, data=None, headers=None, cookies=None, follow=True,
                timeout=HTTP_TIMEOUT):
        """→ (állapotkód, szöveg vagy bájtok, Location fejléc); a válasz fejlécei: self.last_headers"""
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        body = urllib.parse.urlencode(data).encode() if data is not None else (b"" if method == "POST" else None)
        req = urllib.request.Request(url, data=body, method=method, headers=dict(headers or {}))
        if cookies:                                    # a sütitárba (így a többi süti is megy mellette)
            host = urllib.parse.urlsplit(url).hostname or ""
            dom = ".".join(host.split(".")[-2:])
            for k, v in cookies.items():
                self.set_cookie(k, str(v), dom)
        for _ in range(8):
            try:
                with self.opener.open(req, timeout=timeout) as r:
                    self.last_headers = {k.lower(): v for k, v in r.headers.items()}
                    return r.status, r.read(), r.headers.get("Location", "")
            except urllib.error.HTTPError as e:
                self.last_headers = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
                loc = e.headers.get("Location", "") if e.headers else ""
                if e.code in (301, 302, 303, 307) and loc and follow:
                    req = urllib.request.Request(urllib.parse.urljoin(req.full_url, loc), method="GET",
                                                 headers=dict(headers or {}))
                    continue
                return e.code, e.read() or b"", loc
            except TimeoutError:
                raise
            except urllib.error.URLError as e:
                if isinstance(getattr(e, "reason", None), TimeoutError):
                    raise TimeoutError() from e
                raise XiaomiError("Nem érem el a Xiaomi szerverét. Van internetkapcsolat?") from e
            except OSError as e:
                raise XiaomiError("Nem érem el a Xiaomi szerverét. Van internetkapcsolat?") from e
        raise XiaomiError("Túl sok átirányítás a Xiaomi szerverén.")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):          # az átirányítást kézzel követjük (a sütik miatt)
        return None


# ---------------------------------------------------------------- a felhő
class XiaomiCloud:
    def __init__(self, region="de", http=None, state: dict = None):
        self.region = region
        self.http = http or Http()
        st = state or {}
        self.device_id = st.get("device_id") or _rand(6, string.ascii_lowercase)
        self.agent = st.get("agent") or (_rand(18, string.ascii_lowercase) + "-" + _rand(13, "ABCDE")
                                         + " APP/com.xiaomi.mihome APPV/10.5.201")
        self.user_id = st.get("user_id", "")
        self.ssecurity = st.get("ssecurity", "")
        self.service_token = st.get("service_token", "")
        self._sign = ""
        self._context = ""                     # kétlépcsős azonosítás folyamata
        self._flag = 8                         # 8: e-mail, 4: SMS
        self._lp = None                        # QR-kódos belépés: a várakozás címe
        for dom in ("mi.com", "xiaomi.com"):
            self.http.set_cookie("sdkVersion", "accountsdk-18.8.15", dom)
            self.http.set_cookie("deviceId", self.device_id, dom)

    def state(self) -> dict:
        return dict(device_id=self.device_id, agent=self.agent, user_id=self.user_id,
                    ssecurity=self.ssecurity, service_token=self.service_token, region=self.region)

    @property
    def logged_in(self) -> bool:
        return bool(self.ssecurity and self.service_token and self.user_id)

    def _headers(self):
        return {"User-Agent": self.agent, "Content-Type": "application/x-www-form-urlencoded"}

    # --- bejelentkezés
    def login(self, user: str, password: str, captcha: str = ""):
        """Bejelentkezés. NeedVerification / NeedCaptcha / XiaomiError, ha nem sikerül."""
        user = str(user or "").strip()
        if not user or not password:
            raise XiaomiError("Add meg a Xiaomi-fiók e-mail-címét (vagy telefonszámát) és a jelszavát.")
        if not captcha or not self._sign:
            st, body, _ = self.http.request("GET", ACCOUNT + "/pass/serviceLogin",
                                            params={"sid": "xiaomiio", "_json": "true"},
                                            headers=self._headers(), cookies={"userId": user})
            j = _json_text(body.decode("utf-8", "replace") if isinstance(body, bytes) else body)
            self._sign = j.get("_sign", "")
        data = {"sid": "xiaomiio", "hash": hashlib.md5(password.encode()).hexdigest().upper(),
                "callback": "https://sts.api.io.mi.com/sts", "qs": "%3Fsid%3Dxiaomiio%26_json%3Dtrue",
                "user": user, "_sign": self._sign, "_json": "true"}
        if captcha:
            data["captCode"] = captcha
        st, body, _ = self.http.request("POST", ACCOUNT + "/pass/serviceLoginAuth2", params=data,
                                        headers=self._headers(), follow=False)
        j = _json_text(body.decode("utf-8", "replace") if isinstance(body, bytes) else body)
        if str(j.get("ssecurity") or "") and len(str(j["ssecurity"])) > 4:
            self.ssecurity, self.user_id = j["ssecurity"], str(j.get("userId") or "")
            location = j.get("location") or ""
            if not location:
                raise XiaomiError("A Xiaomi nem adott belépési címet. Próbáld újra később.")
            self._finish_location(location)
            return True
        if j.get("notificationUrl"):
            url = j["notificationUrl"]
            raise NeedVerification(url if url.startswith("http") else ACCOUNT + url)
        if j.get("captchaUrl"):
            cu = j["captchaUrl"]
            _st, img, _ = self.http.request("GET", cu if cu.startswith("http") else ACCOUNT + cu,
                                            headers=self._headers())
            raise NeedCaptcha(img if isinstance(img, bytes) else str(img).encode())
        code = j.get("code")
        if code in (70016, 70002) or "password" in str(j.get("desc", "")).lower():
            raise XiaomiError("Hibás felhasználónév vagy jelszó.")
        if code == 87001:
            raise XiaomiError("Hibás ellenőrző kód. Próbáld újra.")
        raise XiaomiError(tr("A bejelentkezés nem sikerült") + (tr(f" (kód: {code})") if code else "") + ".")

    def _finish_location(self, location: str):
        """A belépés utolsó lépése: a location / STS cím → serviceToken süti."""
        self.http.request("GET", location, headers=self._headers())
        self.service_token = self.http.cookie("serviceToken")
        if not self.service_token:
            raise XiaomiError("A Xiaomi nem adott belépési kulcsot. Próbáld újra később.")
        # minden belépési módnál (jelszó, QR, kétlépcsős) a sütiből a valódi, számos azonosító
        self.user_id = self._numeric_user_id() or self.user_id

    def _numeric_user_id(self):
        for v in getattr(self.http, "cookies", lambda n: [])("userId") or []:
            if str(v).isdigit():
                return str(v)
        return self.user_id

    # --- kétlépcsős azonosítás (kód e-mailben vagy SMS-ben) – a Kapocson belül
    def start_verification(self, notification_url: str) -> str:
        """Elküldeti a kódot. → "e-mail" vagy "SMS" (hová ment)."""
        h = self._headers()
        self.http.request("GET", notification_url, headers=h)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(notification_url).query)
        self._context = (q.get("context") or [""])[0]
        if not self._context:
            raise XiaomiError("A Xiaomi ellenőrző oldala nem a várt formájú.")
        base = {"sid": "xiaomiio", "context": self._context, "_locale": "en_US"}
        st, body, _ = self.http.request("GET", ACCOUNT + "/identity/list", params=base, headers=h)
        j = _json_text(body.decode("utf-8", "replace") if isinstance(body, bytes) else body)
        opts = j.get("options") or ([j["flag"]] if "flag" in j else [8])
        self._flag = 8 if 8 in opts else (4 if 4 in opts else 8)
        kind = "Email" if self._flag == 8 else "Phone"
        st, body, _ = self.http.request(
            "POST", ACCOUNT + f"/identity/auth/send{kind}Ticket",
            params=dict(base, _dc=str(int(time.time() * 1000)), mask="0"),
            data={"retry": "0", "icode": "", "_json": "true", "ick": self.http.cookie("ick")}, headers=h)
        j = _json_text(body.decode("utf-8", "replace") if isinstance(body, bytes) else body)
        if j.get("code") not in (0, None):
            if j.get("code") == 70022 or "limit" in str(j).lower():
                raise XiaomiError("Ma már túl sok ellenőrző kódot kértél. Próbáld holnap, vagy lépj be QR-kóddal.")
            raise XiaomiError(f"A Xiaomi nem küldte el a kódot (kód: {j.get('code')}).")
        return "e-mail" if self._flag == 8 else "SMS"

    def finish_verification(self, code: str):
        """A kapott kóddal befejezi a belépést."""
        code = str(code or "").strip()
        if not code or not self._context:
            raise XiaomiError("Írd be a kapott kódot.")
        h = self._headers()
        kind = "Email" if self._flag == 8 else "Phone"
        base = {"sid": "xiaomiio", "context": self._context, "mask": "0", "_locale": "en_US"}
        st, body, loc = self.http.request(
            "POST", ACCOUNT + f"/identity/auth/verify{kind}",
            params=dict(base, _flag=str(self._flag), _json="true"),
            data={"_flag": str(self._flag), "ticket": code, "trust": "true", "_json": "true",
                  "ick": self.http.cookie("ick")}, headers=h, follow=False)
        text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)
        j = _json_text(text)
        if j.get("code") not in (0, None) and not j.get("location"):
            raise XiaomiError("Hibás vagy lejárt kód. Kérj újat.")
        finish = j.get("location") or loc
        if not finish:
            m = re.search(r'https://account\.xiaomi\.com/identity/result/check\?[^"\']+', text)
            finish = m.group(0) if m else ""
        if not finish:
            _st, _b, finish = self.http.request("GET", ACCOUNT + "/identity/result/check",
                                                params={"sid": "xiaomiio", "context": self._context,
                                                        "_locale": "en_US"}, headers=h, follow=False)
        if not finish:
            raise XiaomiError("A Xiaomi nem fejezte be az ellenőrzést. Próbáld újra.")
        end_url = finish
        if "identity/result/check" in finish:
            _st, _b, end_url = self.http.request("GET", finish, headers=h, follow=False)
        if not end_url:
            raise XiaomiError("A Xiaomi nem fejezte be az ellenőrzést. Próbáld újra.")
        st, body, sts = self.http.request("GET", end_url, headers=h, follow=False)
        text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)
        if st == 200 and "Tips" in text:
            st, body, sts = self.http.request("GET", end_url, headers=h, follow=False)
            text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)
        try:
            ep = json.loads(self.http.last_headers.get("extension-pragma") or "{}")
        except ValueError:
            ep = {}
        if not ep.get("ssecurity"):
            raise XiaomiError("A Xiaomi nem adott belépési kulcsot az ellenőrzés után. Próbáld a QR-kódos belépést.")
        self.ssecurity = ep["ssecurity"]
        if not sts:
            i = text.find("https://sts.api.io.mi.com/sts")
            sts = text[i:text.find('"', i)] if i >= 0 else ""
        if not sts:
            raise XiaomiError("A Xiaomi nem adott belépési címet. Próbáld újra.")
        self._finish_location(sts)
        self.user_id = self._numeric_user_id()
        if not self.user_id:
            raise XiaomiError("A Xiaomi nem adta meg a fiók azonosítóját. Próbáld a QR-kódos belépést.")
        return True

    # --- belépés QR-kóddal (a Xiaomi Home appal kell beolvasni; nincs jelszó, kód, captcha)
    def qr_start(self):
        """→ (a QR-kód képe, a belépési link)"""
        st, body, _ = self.http.request("GET", ACCOUNT + "/longPolling/loginUrl", params={
            "_qrsize": "480", "qs": "%3Fsid%3Dxiaomiio%26_json%3Dtrue", "callback": "https://sts.api.io.mi.com/sts",
            "_hasLogo": "false", "sid": "xiaomiio", "serviceParam": "", "_locale": "en_GB",
            "_dc": str(int(time.time() * 1000))})
        j = _json_text(body.decode("utf-8", "replace") if isinstance(body, bytes) else body)
        if not j.get("qr") or not j.get("lp"):
            raise XiaomiError("A Xiaomi nem adott QR-kódot. Próbáld újra később.")
        self._lp, self._qr_timeout = j["lp"], float(j.get("timeout") or 300)
        _st, img, _ = self.http.request("GET", j["qr"])
        return (img if isinstance(img, bytes) else str(img).encode()), str(j.get("loginUrl") or "")

    def qr_wait(self, cancelled=lambda: False) -> bool:
        """Megvárja, amíg az appal beolvasod (legfeljebb a Xiaomi szerinti időkorlátig)."""
        if not self._lp:
            raise XiaomiError("Előbb kérj QR-kódot.")
        end = time.monotonic() + self._qr_timeout
        while time.monotonic() < end:
            if cancelled():
                return False
            try:
                st, body, _ = self.http.request("GET", self._lp, timeout=10)
            except TimeoutError:
                continue
            if st == 200:
                j = _json_text(body.decode("utf-8", "replace") if isinstance(body, bytes) else body)
                if j.get("ssecurity"):
                    self.ssecurity, self.user_id = j["ssecurity"], str(j.get("userId") or "")
                    self._finish_location(j.get("location") or "")
                    return True
            time.sleep(1)
        raise XiaomiError("Lejárt a QR-kód. Kérj újat.")

    # --- titkosított API-hívás
    def call(self, path: str, data: dict) -> dict:
        if not self.logged_in:
            raise XiaomiError("Nincs bejelentkezve a Xiaomi-fiók.")
        url = api_base(self.region) + path
        nonce = make_nonce()
        sn = signed_nonce(self.ssecurity, nonce)
        fields = enc_params(url, "POST", sn, nonce, {"data": json.dumps(data, separators=(",", ":"))},
                            self.ssecurity)
        headers = dict(self._headers())
        headers.update({"Accept-Encoding": "identity", "x-xiaomi-protocal-flag-cli": "PROTOCAL-HTTP2",
                        "MIOT-ENCRYPT-ALGORITHM": "ENCRYPT-RC4"})
        cookies = {"userId": self.user_id, "yetAnotherServiceToken": self.service_token,
                   "serviceToken": self.service_token, "locale": "en_GB", "timezone": "GMT+01:00",
                   "is_daylight": "0", "dst_offset": "0", "channel": "MI_APP_STORE"}
        st, body, _ = self.http.request("POST", url, params=fields, headers=headers, cookies=cookies)
        text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)
        if st in (401, 403):
            raise XiaomiError("A Xiaomi-belépés lejárt: jelentkezz be újra.")
        if st != 200:
            raise XiaomiError(f"A Xiaomi szervere hibát adott ({st}).")
        try:
            res = json.loads(decrypt_rc4(signed_nonce(self.ssecurity, fields["_nonce"]), text).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            try:
                res = json.loads(text)                     # titkosítatlan hibaválasz
            except ValueError:
                raise XiaomiError("Érthetetlen válasz a Xiaomi szerverétől.") from None
        if isinstance(res, dict) and res.get("code") not in (0, None):
            msg = str(res.get("message") or "")
            if res.get("code") in (2, 3) or "auth" in msg.lower() or "token" in msg.lower():
                raise XiaomiError("A Xiaomi-belépés lejárt: jelentkezz be újra.")
            raise XiaomiError(f"A Xiaomi hibát jelzett: {msg or res.get('code')}")
        return res if isinstance(res, dict) else {}

    def devices(self) -> list:
        """A fiók eszközei (az otthonok szerint, ahogy a Xiaomi Home app; ha az nem megy, a régi lista)."""
        raw = []
        try:
            homes = self.call("/v2/homeroom/gethome", {"fg": True, "fetch_share": True, "fetch_share_dev": True,
                                                        "limit": 300, "app_ver": 7})
            for h in (homes.get("result") or {}).get("homelist") or []:
                res = self.call("/v2/home/home_device_list",
                                {"home_owner": int(self.user_id) if str(self.user_id).isdigit() else self.user_id,
                                 "home_id": int(h["id"]) if str(h.get("id", "")).isdigit() else h.get("id"),
                                 "limit": 200, "get_split_device": True, "support_smart_home": True})
                raw += (res.get("result") or {}).get("device_info") or []
        except XiaomiError:
            raw = []
        if not raw:
            res = self.call("/home/device_list", {"getVirtualModel": True, "getHuamiDevices": 1,
                                                  "get_split_device": False, "support_smart_home": True})
            raw = (res.get("result") or {}).get("list") or []
        out, seen = [], set()
        for d in raw:
            did = str(d.get("did") or "")
            if did and did not in seen:
                seen.add(did)
                out.append(dict(did=did, name=str(d.get("name") or ""), model=str(d.get("model") or ""),
                                online=bool(d.get("isOnline", True))))
        return out

    def get_props(self, did: str, pairs: list) -> dict:
        """{(siid, piid): érték}"""
        res = self.call("/miotspec/prop/get",
                        {"params": [{"did": did, "siid": s, "piid": p} for s, p in pairs]})
        out = {}
        for r in res.get("result") or []:
            if r.get("code", 0) == 0 and "value" in r:
                out[(r.get("siid"), r.get("piid"))] = r["value"]
        return out

    def action(self, did: str, siid: int, aiid: int, args=None) -> dict:
        res = self.call("/miotspec/action", {"params": {"did": did, "siid": siid, "aiid": aiid, "in": list(args or [])}})
        r = res.get("result") or {}
        if isinstance(r, dict) and r.get("code", 0) not in (0, 1):
            raise XiaomiError(f"A porszívó nem fogadta el a parancsot (kód: {r.get('code')}).")
        return r


def vacuums(devs: list) -> list:
    return [d for d in devs if ".vacuum." in d["model"] or "sweep" in d["model"] or "roborock" in d["model"]]


# ---------------------------------------------------------------- a típus leírása (miot-spec)
def _short(t: str) -> str:
    """urn:miot-spec-v2:property:battery-level:00000014:xiaomi-c102gl:1 → battery-level"""
    parts = str(t or "").split(":")
    return parts[3] if len(parts) > 3 else ""


def _room_mode_value(svc: dict, piid) -> int:
    """A mód-paraméter értéke szobatakarításhoz: a leírás értéklistájából, ha megnevezi
    (room / segment), különben a Dreame-féle 18."""
    for pr in svc.get("properties") or []:
        if pr.get("iid") != piid:
            continue
        for v in pr.get("value-list") or []:
            d = str(v.get("description") or "").lower()
            if ("room" in d or "segment" in d) and "zone" not in d and isinstance(v.get("value"), int):
                return v["value"]
    return ROOM_MODE_DEFAULT


def parse_spec(spec: dict) -> dict:
    """A leírásból a Kapocsnak kellő azonosítók:
    {"status": (s,p), "fault": (s,p), "battery": (s,p), "charging": (s,p),
     "start": (s,a), "stop": (s,a), "pause": (s,a), "dock": (s,a), "find": (s,a),
     "status_names": {érték: angol név}, "fault_names": {...}}"""
    out = {"status_names": {}, "fault_names": {}}
    for svc in spec.get("services") or []:
        sname, siid = _short(svc.get("type")), svc.get("iid")
        pnames = {pr.get("iid"): _short(pr.get("type")) for pr in svc.get("properties") or []}
        for pr in svc.get("properties") or []:
            pname, piid = _short(pr.get("type")), pr.get("iid")
            vals = {v.get("value"): str(v.get("description") or "") for v in pr.get("value-list") or []}
            if sname in ("vacuum", "robot-cleaner", "sweep") and pname == "status" and "status" not in out:
                out["status"], out["status_names"] = (siid, piid), vals
            elif sname in ("vacuum", "robot-cleaner", "sweep") and pname == "fault" and "fault" not in out:
                out["fault"], out["fault_names"] = (siid, piid), vals
            elif sname == "battery" and pname == "battery-level":
                out["battery"] = (siid, piid)
            elif sname == "battery" and pname == "charging-state":
                out["charging"] = (siid, piid)
        for ac in svc.get("actions") or []:
            aname, aiid = _short(ac.get("type")), ac.get("iid")
            ins = list(ac.get("in") or [])
            if aname == "start-room-sweep" and len(ins) == 1 and "room" not in out:
                out["room"] = (siid, aiid, ins[0])               # szobák takarítása (szobaszámokkal)
                continue
            ext = next((p for p in ins if pnames.get(p) == "clean-extend-data"), None)
            if aname == "start-clean" and ext is not None and len(ins) <= 2 and "room_ext" not in out:
                # Dreame-féle részletes takarítás; a legtöbbnél két bemenet: mód + a szobák listája
                mode_p = next((p for p in ins if p != ext), None)
                out["room_ext"] = (siid, aiid, ext, mode_p)
                if mode_p is not None:
                    out["room_mode"] = _room_mode_value(svc, mode_p)
                continue
            if ins:
                continue                                         # más paraméteres műveletet nem hívunk
            if aname in ("start-sweep", "start-clean", "start-sweep-mop") and "start" not in out:
                out["start"] = (siid, aiid)
            elif aname in ("stop-sweeping", "stop-clean", "stop-sweep") and "stop" not in out:
                out["stop"] = (siid, aiid)
            elif aname in ("pause-sweeping", "pause", "pause-clean") and "pause" not in out:
                out["pause"] = (siid, aiid)
            elif aname in ("start-charge", "go-charging", "back-charge") and "dock" not in out:
                out["dock"] = (siid, aiid)
            elif aname in ("identify", "find-device", "position", "locate") and "find" not in out:
                out["find"] = (siid, aiid)
    return out


def spec_urls(model: str):
    return SPEC_API + "/instances?status=all", SPEC_API + "/instance?type="


def fetch_spec(model: str, http=None, cache_dir: str = None) -> dict:
    """A típus leírása (a gépre mentve: legközelebb nem kell letölteni)."""
    cache_dir = cache_dir or SPEC_DIR
    path = os.path.join(cache_dir, model.replace("/", "_") + ".json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    http = http or Http()
    list_url, inst_url = spec_urls(model)
    st, body, _ = http.request("GET", list_url, timeout=SPEC_LIST_TIMEOUT)
    try:
        insts = json.loads(body).get("instances") or []
    except (ValueError, AttributeError):
        insts = []
    mine = [i for i in insts if i.get("model") == model]
    if st != 200 or not mine:
        raise XiaomiError(f"Nem találom a(z) {model} típus leírását (miot-spec.org).")
    urn = max(mine, key=lambda i: int(i.get("version") or 0))["type"]
    st, body, _ = http.request("GET", inst_url + urllib.parse.quote(urn, safe=":"))
    try:
        spec = json.loads(body)
    except ValueError:
        raise XiaomiError("A típus leírása nem olvasható.") from None
    os.makedirs(cache_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(spec, f)
    return spec


# a szobák takarítása: a típus leírása nem mondja meg, milyen formában várja a szobaszámokat, ezért
# több ismert formát próbálunk (amelyiket a porszívó elfogadja, azt a Kapocs megjegyzi)
ROOM_METHODS = ("lista", "vesszo", "dreame")


def room_command(ids: dict, rooms: list, method: str):
    """→ (siid, aiid, in-paraméterek) a választott szobákhoz; None, ha ez a forma itt nem használható."""
    rooms = [int(r) for r in rooms]
    if method in ("lista", "vesszo") and "room" in ids:
        siid, aiid, piid = ids["room"]
        value = json.dumps(rooms, separators=(",", ":")) if method == "lista" else ",".join(map(str, rooms))
        return siid, aiid, [{"piid": piid, "value": value}]
    if method == "dreame" and "room_ext" in ids:
        siid, aiid, piid, mode_p = (list(ids["room_ext"]) + [None])[:4]
        # [szoba, ismétlés, szívóerő (1: normál), víz (2: közepes), sorrend]
        sel = [[r, 1, 1, 2, i + 1] for i, r in enumerate(rooms)]
        args = [{"piid": piid, "value": json.dumps({"selects": sel}, separators=(",", ":"))}]
        if mode_p is not None:                       # pl. X20+ és a legtöbb Dreame: előbb a mód (szoba)
            args.insert(0, {"piid": mode_p, "value": ids.get("room_mode", ROOM_MODE_DEFAULT)})
        return siid, aiid, args
    return None


def room_methods(ids: dict) -> list:
    return [m for m in ROOM_METHODS if room_command(ids, [1], m) is not None]


def status_text(names: dict, value) -> str:
    en = str(names.get(value, "") or "")
    return STATUS_HU.get(en.lower().strip(), en or (f"állapot {value}" if value is not None else "ismeretlen"))


# ---------------------------------------------------------------- mentés
def load_store(path: str = None) -> dict:
    try:
        with open(path or STORE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_store(d: dict, path: str = None):
    path = path or STORE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)          # belépési kulcs van benne
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, path)


def forget_store(path: str = None):
    try:
        os.remove(path or STORE)
    except OSError:
        pass


__all__ = [n for n in list(globals()) if not n.startswith("_") and n not in (
    "base64", "hashlib", "http", "json", "os", "random", "re", "string", "time", "urllib", "DATA_DIR")]

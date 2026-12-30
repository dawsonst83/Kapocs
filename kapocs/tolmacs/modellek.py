"""Az Élő tolmács letölthető részei: katalógus, letöltés folytatással, ellenőrzés, telepítés, eltávolítás. Qt nélkül.

Minden modell rögzített változat, rögzített ellenőrzőösszeggel. A félbemaradt letöltés a „letoltes” mappában várja a
folytatást, a kész modell csak hibátlan ellenőrzés után kerül a helyére. A Kapocs alaptelepítésében egyik sincs benne.

    python3 -m kapocs.tolmacs.modellek --telepit ajanlott      (az install.sh --tolmacs is ezt hívja)"""
import hashlib
import fcntl
from contextlib import contextmanager
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ENGINE = ("faster-whisper==1.2.1", "ctranslate2==4.9.5", "onnxruntime==1.32.0", "piper-tts==1.9.3", "sentencepiece==0.2.3")
CUDA = ("nvidia-cublas-cu12==12.9.3.13",)
MB = 1000 * 1000
_HF = "https://huggingface.co/"
_OPUS = "https://object.pouta.csc.fi/"
_TOKENS = ("tokenizer.json", 2203239, "git:7818adb6de9fa3064d3ff81226fdd675be1f6344")
_WORDS = ("vocabulary.txt", 459861, "git:c9074644d9d1205686f16d411564729461324b75")


@dataclass(frozen=True)
class File:
    url: str
    name: str
    size: int
    check: str = ""                          # sha256, vagy „git:” és a git-azonosító; a zipeknél a tartalmát ellenőrizzük


@dataclass(frozen=True)
class Model:
    key: str
    group: str                               # motor, felismeres, forditas, hang, gyorsitas
    title: str
    size: int                                # letöltendő bájtok
    room: int                                # ennyi hely kell a telepítéséhez
    licence: str
    source: str                              # a forrás oldala, a licenc is itt olvasható
    version: str
    files: tuple = ()
    inside: tuple = ()                       # (fájlnév a zipben, sha256)
    pair: str = ""
    note: str = ""


def _whisper(key, title, revision, files, note=""):
    repo = "Systran/faster-whisper-" + key
    rows = tuple(File(f"{_HF}{repo}/resolve/{revision}/{name}", name, size, check) for name, size, check in files)
    size = sum(f.size for f in rows)
    return Model("whisper-" + key, "felismeres", title, size, size, "MIT", _HF + repo, revision[:10], rows, note=note)


def _opus(key, title, pair, path, size, npz, yml, source, target, vocab, prefix, licence, note=""):
    name = path.rsplit("/", 1)[1].replace("%2B", "+")
    inside = ((prefix + ".model1.npz.best-perplexity.npz", npz), ("decoder.yml", yml), ("source.spm", source), ("target.spm", target),
              (re.sub(r"\.transformer.*", "", prefix) + ".vocab.yml", vocab))
    return Model(key, "forditas", title, size, int(size * 2.6), licence, "https://github.com/Helsinki-NLP/Opus-MT", npz[:10],
                 (File(_OPUS + path, name, size),), inside, pair, note)


def display_name(model):
    if model.group != "hang":
        return model.title
    from ..nyelv import tr
    kind = tr("férfihang") if model.key == "hang-imre" else tr("női hang")
    return f"{model.title} – {kind}"


def _voice(key, title, check, git, size):
    revision = "b35e8d70c72a6e090b48d2886a80bce91d8a9593"
    root = f"{_HF}rhasspy/piper-voices/resolve/{revision}/hu/hu_HU/{key}/medium/hu_HU-{key}-medium.onnx"
    return Model("hang-" + key, "hang", title, 63221984 + size, 63221984 + size, "CC0 (hangfelvételek), MIT (modell)",
                 f"{_HF}rhasspy/piper-voices/tree/main/hu/hu_HU/{key}", check[:10],
                 (File(root, "hang.onnx", 63221984, check), File(root + ".json", "hang.onnx.json", size, "git:" + git)))


_ALIGN = "opus.spm32k-spm32k.transformer-align"
_YML = "29ddfbbf6e9e97f160da3dfb0854d32069af9cddca00cf45eaffd2c44c6a619d"
_APACHE = "Apache 2.0 vagy CC-BY 4.0 (Helsinki-NLP, OPUS-MT)"
MODELS = (
    Model("motor", "motor", "A tolmács motorja", 153 * MB, 640 * MB, "MIT (Faster-Whisper, CTranslate2, ONNX Runtime), GPL-3.0 (Piper), Apache 2.0",
          "https://pypi.org/project/faster-whisper/", hashlib.sha256(" ".join(ENGINE).encode()).hexdigest()[:10],
          note="Külön mappába kerül, a rendszer Python-csomagjaihoz nem nyúl."),
    _whisper("tiny", "Whisper Tiny", "d90ca5fe260221311c53c58e660288d3deb8d356", (
        ("config.json", 2249, "git:3baa18e2b321a2f489614607852a729fcd516480"),
        ("model.bin", 75538270, "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1"), _TOKENS, _WORDS), "Gyengébb számítógéphez"),
    _whisper("base", "Whisper Base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", (
        ("config.json", 2309, "git:867cf1a0fece1394e01d55e287ba2f09a577c046"),
        ("model.bin", 145217532, "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"), _TOKENS, _WORDS), "Takarékos működés"),
    _whisper("small", "Whisper Small", "536b0662742c02347bc0e980a01041f333bce120", (
        ("config.json", 2370, "git:e5047537059bd8f182d9ca64c470201585015187"),
        ("model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"), _TOKENS, _WORDS), "Általános használat"),
    _whisper("medium", "Whisper Medium", "08e178d48790749d25932bbc082711ddcfdfbc4f", (
        ("config.json", 2257, "git:242aa06a480a7b5509375c645097e87af5136774"),
        ("model.bin", 1527906378, "9b45e1009dcc4ab601eff815b61d80e60ce3fd8c74c1a14f4a282258286b51ae"), _TOKENS, _WORDS), "Jobb felismerési minőség"),
    _whisper("large-v3", "Whisper Large", "edaa852ec7e145841d8ffdb056a99866b5f0a478", (
        ("config.json", 2394, "git:75336feae814999bae6ccccdecf177639ffc6f9d"),
        ("model.bin", 3087284237, "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1"),
        ("preprocessor_config.json", 340, "git:931c77a740890c46365c7ae0c9d350ba3cca908f"),
        ("tokenizer.json", 2480617, "git:3a5e2ba63acdcac9a19ba56cf9bd27f185bfff61"),
        ("vocabulary.json", 1068114, "git:0adcd01e7c237205d593b707e66dd5d7bc785d2d")), "Erősebb számítógéphez"),
    _opus("en-hu-pontos", "Angol → Magyar (pontosabb)", "en-hu", "Tatoeba-MT-models/eng-hun/opusTCv20210807%2Bbt_transformer-big_2022-02-25.zip",
          871723160, "27d7dfc0c57151afc83e048b9c8280f7d84996be89e442a5507bf897f7dbae8e", "a01479b996ec65f9113730c7e717242c58dd1f31039d323ed7cbd595d54e6052",
          "3850fefdba11c1abc87aacd021530c977b26f095dc6f800a674baa112513208d", "b5d97cc1e75ab4fec33b9dc0490f078329057d0ab37069ea086394c2be10c0ac",
          "5394cff41fde1152b5f3675d8052b34c669964582b3540189075816f85bec662", "opusTCv20210807+bt.spm32k-spm32k.transformer-big",
          _APACHE, "Ajánlott. Telepítve kb. 240 MB."),
    _opus("en-hu", "Angol → Magyar (kisebb)", "en-hu", "OPUS-MT-models/en-hu/opus-2019-12-18.zip", 284024698,
          "5ba3dab00a5ba8e64892923c970a659262a1089ae04cc12cf3c4f85d5a26a291", _YML,
          "13cc9fb7021c19589da645e49efe801ac51e9563db22da262156903ddb98cea6", "e53f2bee88be1541f17929195532b2c77e5bbd6dfb69aeb0589d8fe457a2b6b0",
          "930297ea9798b84c8b85afcd05a553e7e9d39194a672e0a11b4af5ff2ada8cda", _ALIGN, _APACHE, "Telepítve kb. 80 MB."),
    _opus("de-hu", "Német → Magyar", "de-hu", "OPUS-MT-models/de-hu/opus-2020-01-20.zip", 276823512,
          "3c5033ac83c2ef1e178f7724cbec0a6623f332a1618af5fcedb75d50750ae040", _YML,
          "de3b166a4308953ed8a7314d49fa86eccda1d04ddd05690cee6670b01892e271", "246054185680358e2fe8ea9ba30e108b5285dcd50baa9c10d84178dcbd152388",
          "975439e1a4f8d2be067c4bfddddd792fab3c2e6cb92f89465343d83c6ff2b2a1", _ALIGN, _APACHE),
    _opus("fr-hu", "Francia → Magyar", "fr-hu", "OPUS-MT-models/fr-hu/opus-2020-01-26.zip", 276625564,
          "d910a21fe7fe1651c8d381ed8c5d99185123d6f499e08a4e4d735817e17788d9", _YML,
          "3a8322bd705aa924283bdea2ac8b6dde43722ef2cf8676b6337dfdeac81362f5", "2492f23c9fd0b22bbfccf611b7bfa96f618afae7198974dbc138aa7e9304b677",
          "cbe4a178c1e0908e182a0faab748fcc2f78892cbc6404b0b562341c4da6d437c", _ALIGN, _APACHE),
    _opus("it-en", "Olasz → Angol", "it-en", "OPUS-MT-models/it-en/opus-2019-12-18.zip", 318110062,
          "54598ff6b28f1ea792d52002aa493fc4c95eb4153813455ae21dea2059911ffa", _YML,
          "1bd307e2756991d470e4b40172147f7889b46a323b1a9a2150e66274825b1f21", "5d0ea845f1daa59c379e797de366607b75594935f7c6d476c933e527bf25e0a8",
          "e54e7bc671af19f357673d682ba3125cf6be0a4fe72f731bed3ea5b92f6f011d", _ALIGN, _APACHE, "Olasz felirathoz, az angol–magyarral együtt."),
    _opus("es-en", "Spanyol → Angol", "es-en", "Tatoeba-MT-models/spa-eng/opus%2Bbt-2021-04-30.zip", 289458848,
          "c779786b4c8912ccf5a020648a1bfcbfc690ca4d7af01291a23cb94db1f6a669", "b14a9a0739c85b0c1daa480903d7c0a9daad3fff65c34705f3273df1cd521047",
          "e236ee6d866b635c0142114f8647f39831f9d92534aa2aad75c942f6a78ad0e3", "4dd547c24816a335e7b0b2e63376a8f1b3cbfc671eda5ab808dd44fdadaa8791",
          "70a4abeee6024920b9c7490c6c0b4bc8e0ba6f47728a312bf17c6ccd6067e7d3", "opus+bt.spm32k-spm32k.transformer-align", _APACHE,
          "Spanyol felirathoz, az angol–magyarral együtt."),
    _voice("anna", "Anna", "134086669d0c0565672a4d9db812d8a8578d8dfc8f675a3f730456cf535bd1f2", "3b71e9aa00d4c8afca5f894e2d19b255bff99fa3", 6106),
    _voice("berta", "Berta", "dfab34c778ca19b3c8aa9a87dc1f542def96810419920f51330567093068478b", "45ddfe19dd892ef9b17d09a08f8d6280ace281f0", 6109),
    _voice("imre", "Imre", "bcec8e6e5404baca0fcaf2895da4d02d414d3340b9f80bd94a2112b5c67061ae", "362f3952a6930d80262142e1287d87e1b38ae643", 6106),
    Model("qwen4b", "kontextus", "Qwen3 4B + llama.cpp", 2522159024, 2800 * MB, "Apache-2.0 + MIT",
          "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF", "a06e946bb6-b13805",
          (File(_HF + "unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/a06e946bb6b655725eafa393f4a9745d460374c9/"
                "Qwen3-4B-Instruct-2507-Q4_K_M.gguf", "model.gguf", 2497281120,
                "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597"),
           File("https://github.com/ggml-org/llama.cpp/releases/download/b13805/llama-b13805-bin-ubuntu-x64.tar.gz",
                "bin.tgz", 24877904, "6c2631f792b1e86b9da1f8b9863b8013029a0a435f6091ce5f2c0c598261fad4")),
          note="Helyi fordítás az előző két részlettel. Linux x86-64, CPU. Az OPUS-MT a tartalék."),
    Model("cuda", "gyorsitas", "NVIDIA-gyorsítás", 582 * MB, 1900 * MB, "NVIDIA CUDA Toolkit EULA (zárt forráskódú)",
          "https://docs.nvidia.com/cuda/eula/", hashlib.sha256(" ".join(CUDA).encode()).hexdigest()[:10],
          note="A Medium és a Large modellhez. A telepítésével az NVIDIA feltételeit fogadod el."),
)
BY_KEY = {m.key: m for m in MODELS}
GROUPS = (("motor", "Motor"), ("felismeres", "Beszédfelismerés"), ("forditas", "Fordítás"), ("kontextus", "Szövegkörnyezet"), ("hang", "Magyar hangok"), ("gyorsitas", "Gyorsítás"))
BASIC = ("motor", "whisper-small", "en-hu-pontos", "hang-anna")


class Cancelled(Exception):
    """A felhasználó megszakította; a letöltött rész megmarad."""


def base() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "kapocs" / "tolmacs"


def folder(key) -> Path:
    return base() / "motor" if key in ("motor", "cuda") else base() / "modellek" / key


def python() -> str:
    return str(base() / "motor" / "bin" / "python")


def _marker(key) -> Path:
    return folder(key) / ("cuda.json" if key == "cuda" else "kesz.json")


def _mark(key) -> dict:
    try:
        data = json.loads(_marker(key).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def state(key) -> str:
    """„” (nincs meg), „kesz” vagy „regi” (van újabb változat, vagy a rendszer Pythonja azóta frissült)."""
    mark = _mark(key)
    if not mark:
        return ""
    if key in ("motor", "cuda") and mark.get("python") != "%d.%d" % sys.version_info[:2]:
        return "regi"
    return "kesz" if mark.get("valtozat") == BY_KEY[key].version else "regi"


def usable(key) -> bool:
    """A régi modell a frissítéséig használható marad; a motor csak a hozzá való Pythonnal fut."""
    return state(key) == "kesz" or state(key) == "regi" and key not in ("motor", "cuda")


def installed(group) -> list:
    return [m.key for m in MODELS if m.group == group and usable(m.key)]


def translators() -> dict:
    """{„en-hu”: mappa}; ha mindkét angol megvan, a pontosabb."""
    out = {}
    for m in MODELS:
        if m.group == "forditas" and m.pair not in out and usable(m.key):
            out[m.pair] = str(folder(m.key))
    return out


def used(key="") -> int:
    """Egy rész vagy az egész tolmács helyfoglalása bájtban."""
    total = 0
    for root, _, names in os.walk(folder(key) if key else base()):
        for name in names:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                continue
    return total


def leftovers() -> int:
    """A félbemaradt letöltések mérete."""
    return sum(f.stat().st_size for f in (base() / "letoltes").rglob("*") if f.is_file()) if (base() / "letoltes").is_dir() else 0


def clear_leftovers():
    shutil.rmtree(base() / "letoltes", ignore_errors=True)


@contextmanager
def exclusive():
    base().mkdir(parents=True, exist_ok=True)
    fd = os.open(base(), os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("A Tolmács telepítése vagy eltávolítása folyamatban van.") from None
        yield
    finally:
        os.close(fd)


def removable():
    # Az előzményeket, naplókat és az ismeretlen könyvtárakat nem érintjük.
    if base().is_symlink():
        raise RuntimeError("A Tolmács mappája szimbolikus hivatkozás.")
    targets = []
    for key in BY_KEY:
        if key == "cuda":
            continue
        for path in (folder(key), folder(key).with_name(key + ".elozo"), base() / "letoltes" / key):
            if path.parent.is_symlink() or path.is_symlink() or path.is_mount():
                raise RuntimeError("Hivatkozott vagy csatolt könyvtár nem távolítható el.")
            if path.is_dir():
                targets.append(path)
    return targets


def remove_all():
    with exclusive():
        for path in removable():
            shutil.rmtree(path)


def remove(key):
    with exclusive():
        _remove(key)


def _remove(key):
    """Egy rész eltávolítása. A motorral a benne lévő NVIDIA-gyorsítás is megy."""
    if key == "cuda":
        _pip("uninstall", "-y", *(p.split("==")[0] for p in CUDA))
        _marker("cuda").unlink(missing_ok=True)
        return
    where = folder(key)
    _marker(key).unlink(missing_ok=True)                 # ha a törlés félbemarad, akkor se tűnjön késznek
    if where.is_dir() and where.resolve().is_relative_to(base().resolve()):
        shutil.rmtree(where)


# ---------------------------------------------------------------- letöltés
def _digest(path, check, cancelled) -> bool:
    kind, wanted = ("git", check[4:]) if check.startswith("git:") else ("sha256", check)
    h = hashlib.sha1(b"blob %d\0" % path.stat().st_size, usedforsecurity=False) if kind == "git" else hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(4 << 20):
            if cancelled():
                raise Cancelled
            h.update(block)
    return h.hexdigest() == wanted


def fetch(file, where, step, cancelled, tries=4) -> Path:
    """Egy fájl a `where` mappába; a félbemaradtat folytatja. step(n): ennyi új bájt érkezett (folytatásnál a meglévő is)."""
    done, part, tag = where / file.name, where / (file.name + ".part"), where / (file.name + ".etag")
    where.mkdir(parents=True, exist_ok=True)
    if done.is_file():
        if not file.check or _digest(done, file.check, cancelled):
            step(done.stat().st_size)
            return done
        done.unlink()
    counted = 0
    for attempt in range(tries):
        have = part.stat().st_size if part.is_file() else 0
        headers = {"User-Agent": "Kapocs", "Accept-Encoding": "identity"}
        if have and tag.is_file():
            headers.update({"Range": f"bytes={have}-", "If-Range": tag.read_text(encoding="ascii")})
        try:
            with urllib.request.urlopen(urllib.request.Request(file.url, headers=headers), timeout=30) as answer:
                resumed = answer.status == 206
                etag = answer.headers.get("ETag", "")
                if etag and not etag.startswith("W/"):
                    tag.write_text(etag, encoding="ascii")
                else:
                    tag.unlink(missing_ok=True)
                have = have if resumed else 0
                step(have - counted)
                counted = have
                with open(part, "ab" if resumed else "wb") as out:
                    while block := answer.read(256 << 10):
                        if cancelled():
                            raise Cancelled
                        out.write(block)
                        counted += len(block)
                        step(len(block))
                expected = have + int(answer.headers.get("Content-Length") or counted - have)
            if counted < expected:
                raise OSError("megszakadt")
            break
        except urllib.error.HTTPError as error:
            if error.code == 416:                        # a félkész fájl már nem illik a szerveren lévőhöz
                part.unlink(missing_ok=True)
            elif error.code < 500 and error.code != 429:
                raise RuntimeError("A letöltés forrása nem elérhető.") from error
        except OSError as error:
            if attempt == tries - 1:
                raise RuntimeError("Megszakadt a letöltés. A Letöltés gombbal onnan folytatható, ahol tartott.") from error
        for _ in range(10 * (attempt + 1)):
            if cancelled():
                raise Cancelled
            time.sleep(0.1)
    else:
        raise RuntimeError("Megszakadt a letöltés. A Letöltés gombbal onnan folytatható, ahol tartott.")
    if file.check and not _digest(part, file.check, cancelled):
        part.unlink()
        tag.unlink(missing_ok=True)
        raise RuntimeError("A letöltött fájl sérült, ezért töröltem. Próbáld újra.")
    tag.unlink(missing_ok=True)
    part.replace(done)
    return done


def _pip(*args, timeout=900, executable=None):
    """A tolmács saját pipje; a felhasználó pip-beállításai nem térítik el."""
    return subprocess.run([executable or python(), "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", *args], capture_output=True, text=True,
                          timeout=timeout)


def _relocate_launchers(staging, final):
    """A venv indítóiban abszolút út van. Költözés előtt a végleges mappára állítjuk."""
    old, new = os.fsencode(staging), os.fsencode(final)
    for path in [staging / "pyvenv.cfg", *(staging / "bin").iterdir()]:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
            continue
        data = path.read_bytes()
        if old in data and b"\0" not in data:
            path.write_bytes(data.replace(old, new))


class Install:
    """Egy rész telepítése háttérszálon. progress(kész bájt, összes bájt, mit csinál)."""

    def __init__(self, model, progress=lambda done, total, text: None):
        self.model, self.progress = model, progress
        self.stop, self.done, self.total, self.lock, self.shown = threading.Event(), 0, model.size, threading.Lock(), 0.0

    def cancel(self):
        self.stop.set()

    def _step(self, count):
        with self.lock:
            self.done += count
            now = time.monotonic()
            if now - self.shown < 0.15 and self.done < self.total:
                return
            self.shown = now
        self.progress(min(self.done, self.total), self.total, "Letöltés…")

    def _say(self, text):
        self.progress(self.total, self.total, text)

    def _check(self):
        if self.stop.is_set():
            raise Cancelled

    def run(self):
        with exclusive():
            self._install()

    def _install(self):
        """Hibánál RuntimeError a felhasználónak szóló szöveggel; megszakításkor Cancelled."""
        try:
            base().mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(base()).free
            if free < self.model.room + 300 * MB:
                raise RuntimeError(f"Kevés a szabad hely: {(self.model.room + 300 * MB) / 1e9:.1f} GB kellene, {free / 1e9:.1f} GB van.")
            {"kontextus": self._context, "motor": self._engine, "gyorsitas": self._cuda, "forditas": self._opus}.get(self.model.group, self._plain)()
        except (OSError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
            raise RuntimeError(f"A telepítés nem sikerült: {error}") from error

    def _finish(self, ready=None):
        key = self.model.key
        mark = {"valtozat": self.model.version, "python": "%d.%d" % sys.version_info[:2], "mikor": time.strftime("%Y-%m-%d %H:%M")}
        marker = _marker(key)
        if ready is None:
            marker.write_text(json.dumps(mark), encoding="utf-8")
        else:
            final = folder(key)
            final.parent.mkdir(parents=True, exist_ok=True)
            (ready / marker.name).write_text(json.dumps(mark), encoding="utf-8")
            self._check()
            backup = final.with_name(final.name + ".elozo")
            if backup.exists():
                if not final.exists():
                    backup.rename(final)
                else:
                    shutil.rmtree(backup)
            if final.exists():
                final.rename(backup)
            try:
                ready.rename(final)
            except OSError:
                if backup.exists():
                    backup.rename(final)
                raise
            shutil.rmtree(backup, ignore_errors=True)
        shutil.rmtree(base() / "letoltes" / key, ignore_errors=True)

    def _files(self, files, where):
        with ThreadPoolExecutor(8) as pool:
            waiting = [pool.submit(fetch, f, where, self._step, self.stop.is_set) for f in files]
            try:
                return [w.result() for w in waiting]
            except BaseException:
                failed = not self.stop.is_set()
                self.stop.set()                          # a többi szál se töltsön tovább
                for w in waiting:
                    w.exception()
                if failed:
                    self.stop.clear()
                raise

    def _context(self):
        path = base() / "letoltes" / self.model.key
        _, archive = self._files(self.model.files, path)
        self._check()
        self._say("Telepítés…")
        try:
            with tarfile.open(archive, "r:gz") as bundle:
                bundle.extractall(path, filter="data")
        except tarfile.TarError as exc:
            raise RuntimeError("A helyi fordító nem indítható.") from exc
        binary = path / "llama-b13805" / "llama-server"
        result = subprocess.run([str(binary), "--version"], capture_output=True, timeout=20, check=False)
        if result.returncode:
            raise RuntimeError("A helyi fordító nem indítható.")
        self._check()
        archive.unlink()
        self._finish(path)

    def _plain(self):
        where = base() / "letoltes" / self.model.key
        self._files(self.model.files, where)
        self._say("Telepítés…")
        self._finish(where)

    def _opus(self):
        """A Marian-modell kicsomagolása, ellenőrzése, és tömörítése a CTranslate2 alakjára; a zip utána törlődik."""
        if state("motor") != "kesz":
            raise RuntimeError("Előbb a tolmács motorját kell telepíteni.")
        where = base() / "letoltes" / self.model.key
        archive = self._files(self.model.files, where)[0]
        self._say("Ellenőrzés…")
        raw, ready = where / "nyers", where / "kesz"
        for old in (raw, ready):
            shutil.rmtree(old, ignore_errors=True)
        raw.mkdir()
        with zipfile.ZipFile(archive) as z:
            for name, check in self.model.inside:
                self._check()
                with z.open(name) as source, open(raw / name, "wb") as out:
                    shutil.copyfileobj(source, out, 4 << 20)
                if not _digest(raw / name, check, self.stop.is_set):
                    archive.unlink()
                    raise RuntimeError("A letöltött fájl sérült, ezért töröltem. Próbáld újra.")
        self._say("Átalakítás…")
        code = "import sys; from ctranslate2.converters.opus_mt import main; sys.exit(main())"
        made = subprocess.run([python(), "-I", "-c", code, "--model_dir", str(raw), "--output_dir", str(ready), "--quantization", "int8"],
                              capture_output=True, text=True, timeout=900)
        if made.returncode or not (ready / "model.bin").is_file():
            raise RuntimeError("A fordítómodell átalakítása nem sikerült: " + made.stderr.strip()[-300:])
        for name in ("source.spm", "target.spm"):
            shutil.move(raw / name, ready / name)
        self._check()
        self._finish(ready)

    def _wheels(self, names, *options, executable=None):
        """A pip kiválasztja a csomagokat, a letöltés a Kapocsé (folytatható, ellenőrzött), a telepítés újra a pipé."""
        self.progress(0, self.total, "Csomagok kiválasztása…")
        report = _pip("install", "--dry-run", "--ignore-installed", "--only-binary=:all:", "--quiet", "--report", "-", *options, *names, executable=executable)
        try:
            chosen = [i["download_info"] for i in json.loads(report.stdout)["install"]]
            files = [File(c["url"], c["url"].rsplit("/", 1)[1], 0, c["archive_info"]["hashes"]["sha256"]) for c in chosen]
        except (ValueError, KeyError, TypeError) as error:
            raise RuntimeError("A tolmács csomagjai nem érhetők el: " + (report.stderr.strip()[-300:] or str(error))) from error
        got = self._files(files, base() / "letoltes" / self.model.key)
        self._check()
        self._say("Telepítés…")
        done = _pip("install", "--no-index", "--no-deps", "--quiet", *map(str, got), executable=executable)
        if done.returncode:
            raise RuntimeError("A csomagok telepítése nem sikerült: " + done.stderr.strip()[-300:])

    def _engine(self):
        # A működő motor a próba végéig érintetlen marad.
        with tempfile.TemporaryDirectory(dir=base(), prefix=".motor-") as tmp:
            self._build_engine(Path(tmp) / "motor")

    def _build_engine(self, where):
        executable = str(where / "bin" / "python")
        self.progress(0, self.total, "Külön környezet készítése…")
        system = "/usr/bin/python3" if os.access("/usr/bin/python3", os.X_OK) else sys.executable
        made = subprocess.run([system, "-I", "-m", "venv", str(where)], capture_output=True, text=True, timeout=180)
        if made.returncode:
            raise RuntimeError("A külön Python-környezet nem készült el: " + (made.stderr or made.stdout).strip()[-300:])
        self._wheels(ENGINE, executable=executable)
        check = subprocess.run([executable, "-I", "-c", "import faster_whisper, ctranslate2, piper_tts, sentencepiece, onnxruntime"],
                               capture_output=True, text=True, timeout=120)
        if check.returncode:
            raise RuntimeError("A motor nem indul el: " + check.stderr.strip()[-300:])
        _relocate_launchers(where, folder("motor"))
        self._finish(where)

    def _cuda(self):
        if state("motor") != "kesz":
            raise RuntimeError("Előbb a tolmács motorját kell telepíteni.")
        self._wheels(CUDA, "--no-deps")
        self._finish()


def main(args):
    import argparse
    parser = argparse.ArgumentParser(description="Az Élő tolmács letölthető részei")
    parser.add_argument("--telepit", nargs="+", metavar="RÉSZ", help="ajanlott, vagy: " + ", ".join(BY_KEY))
    parser.add_argument("--lista", action="store_true")
    options = parser.parse_args(args)
    if options.telepit:
        keys = [k for name in options.telepit for k in (BASIC if name == "ajanlott" else (name,))]
        unknown = [k for k in keys if k not in BY_KEY]
        if unknown:
            parser.error("ismeretlen rész: " + ", ".join(unknown))
        for key in sorted(dict.fromkeys(keys), key=lambda k: k != "motor"):
            if state(key) == "kesz":
                print(f"{BY_KEY[key].title}: megvan")
                continue

            def show(done, total, text, title=BY_KEY[key].title):
                print(f"\r{title}: {text} {done / 1e6:.0f} / {total / 1e6:.0f} MB   ", end="", flush=True)
            Install(BY_KEY[key], show).run()
            print(f"\r{BY_KEY[key].title}: kész" + " " * 40)
        return
    for m in MODELS:
        print(f"{m.key:16} {m.size / 1e6:7.0f} MB  {state(m.key) or '–':5}  {m.title}  [{m.licence}]")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (RuntimeError, OSError) as problem:
        sys.exit(f"\n{problem}")
    except (KeyboardInterrupt, Cancelled):
        sys.exit("\nMegszakítva. Újraindításkor onnan folytatja, ahol tartott.")

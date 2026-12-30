"""Választható helyi fordító. A llama.cpp csak egy privát Unix-foglalaton figyel."""
import http.client
import json
import os
import re
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .pipewire import bound

SYSTEM = ("Translate current from English into fluent Hungarian. Use the Hungarian draft as a reference. "
          "Use previous only to clarify the meaning, and apply terminology. "
          "Return only the Hungarian translation of current.")


def checked_result(text, draft, result):
    """Ha a vázlat helyesen átvette a számokat, ne engedjünk új vagy elveszett számot."""
    def digits(value):
        # Egy időpont vagy tizedes szám részeit ne lehessen felcserélni.
        return sorted(x.replace(",", ".") for x in re.findall(r"\d+(?:[.,:]\d+)*", value))

    if not result or len(result) > 3 * len(text) + 32:
        return draft
    if digits(text) == digits(draft) and digits(text) != digits(result):
        return draft
    return result


def contextual_terms(text, previous, glossary, language):
    """Egyértelmű szövegkörnyezetben adjunk támpontot, a saját szótár elsőbbségével."""
    terms = terms_for(text, glossary)
    if language != "en" or len(terms) >= 8:
        return terms
    context = " ".join([*previous[-2:], text])
    candidates = {}
    for pattern, clue, target in (
        (r"trunks?", r"elephants?", "ormány"),
        (r"trunks?", r"cars?|automobiles?", "csomagtartó"),
        (r"bank", r"river|stream|creek", "part"),
        (r"bank", r"deposit|loan|mortgage", "bank"),
    ):
        match = re.search(r"\b(" + pattern + r")\b", text, re.I)
        if not match or not re.search(r"\b(" + clue + r")\b", context, re.I):
            continue
        word = match.group().casefold()
        if any(re.search(r"\b" + word + r"\b", key, re.I) for key in terms):
            continue
        if word in ("trunk", "trunks") and re.search(r"\b(trees?|swim|swimming)\b", text, re.I):
            continue
        candidates.setdefault(word, set()).add(target)
    for word, choices in candidates.items():
        if len(choices) == 1 and len(terms) < 8:
            terms[word] = next(iter(choices))
    return terms


class LocalConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.host)


def terms_for(text, glossary):
    terms = {}
    for row in glossary.splitlines():
        source, sep, target = row.partition("=")
        source, target = source.strip(), target.strip()
        if sep and source and target and re.search(r"(?<!\w)" + re.escape(source) + r"(?!\w)", text, re.I):
            terms[source[:80]] = target[:80]
            if len(terms) >= 8:
                break
    return terms


class Context:
    def __init__(self, path, threads):
        folder = Path(path)
        self.lock = threading.Lock()
        self.tmp = tempfile.TemporaryDirectory(prefix="kt-")
        self.address = os.path.join(self.tmp.name, "t.sock")
        self.process = None
        try:
            self.process = subprocess.Popen(bound([
                str(folder / "llama-b13805" / "llama-server"), "-m", str(folder / "model.gguf"),
                "-t", str(threads), "-tb", str(threads), "-ngl", "0", "-np", "1", "-c", "2048",
                "--offline", "--no-webui", "--no-slots", "--host", self.address,
            ]), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env={k: v for k, v in os.environ.items() if not k.startswith("LLAMA_ARG_")})
        except OSError:
            self.close()
            raise

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(0.7)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.tmp.cleanup()

    def translate(self, text, previous, glossary, live, language="en", draft=""):
        if len(text) > 900:
            return draft
        payload = {"previous": previous[-2:], "current": text, "terminology": contextual_terms(text, previous, glossary, language), "draft": draft}
        source = {"de": "German", "fr": "French", "it": "Italian", "es": "Spanish"}.get(language, "English")
        messages = [{"role": "system", "content": SYSTEM.replace("English", source)},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        data = json.dumps({"messages": messages, "temperature": 0, "max_tokens": min(384, 40 + len(text))})
        deadline = time.monotonic() + (5 if live else 12)
        with self.lock:
            while time.monotonic() < deadline and self.process.poll() is None:
                conn = LocalConnection(self.address, timeout=max(.1, deadline - time.monotonic()))
                try:
                    conn.request("POST", "/v1/chat/completions", data, {"Host": "localhost", "Content-Type": "application/json"})
                    response = conn.getresponse()
                    if response.status == 200:
                        choice = json.loads(response.read(65536))["choices"][0]
                        result = choice["message"]["content"].strip()
                        if choice["finish_reason"] == "stop":
                            return checked_result(text, draft, result)
                        return draft
                    if response.status != 503:
                        break
                except (FileNotFoundError, ConnectionRefusedError):
                    pass
                except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError):
                    break
                finally:
                    conn.close()
                time.sleep(.08)
        return ""

"""Felhasználónkénti helyi csatorna, új kulcs minden Kapocs-indításkor."""
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import stat
import tempfile

from PyQt6.QtCore import QTimer
from PyQt6.QtNetwork import QLocalSocket

MAX_SIZE = 4 * 1024 * 1024
ANSWER_MS = 12000               # ennyit vár a hívó: a futó Kapocs lehet épp elfoglalt, az üzenet attól még megérkezik
IDLE_MS = 20000                 # ennyi után bontja a Kapocs a félbehagyott kapcsolatot; a hívónál később


def directory():
    root = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    base = Path(root) / ("kapocs-" + str(os.getuid()))
    base.mkdir(mode=0o700, exist_ok=True)
    info = base.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("Nem biztonságos Kapocs munkamappa")
    return base


def new_key():
    key = secrets.token_bytes(32)
    base = directory()
    with tempfile.NamedTemporaryFile(dir=base, delete=False) as f:
        f.write(key)
    os.replace(f.name, base / "session")
    return key


def mac(key, data):
    return hmac.digest(key, data, hashlib.sha256)


def send(payload, timeout=300):
    sock = QLocalSocket()
    sock.connectToServer(str(directory() / "socket"))
    if not sock.waitForConnected(timeout):
        return False

    def read_exact(n):
        while sock.bytesAvailable() < n:
            if not sock.waitForReadyRead(ANSWER_MS):
                return b""
        return bytes(sock.read(n))

    try:
        key = (directory() / "session").read_bytes()
        if len(key) != 32 or not 0 < len(payload) <= MAX_SIZE:
            raise ValueError("Érvénytelen helyi kérés")
        nonce = secrets.token_bytes(32)
        sock.write(nonce)
        sock.flush()
        proof = read_exact(64)
        challenge = nonce + proof[:32]
        if len(proof) != 64 or not hmac.compare_digest(proof[32:], mac(key, b"S" + challenge)):
            raise ValueError("A Kapocs hitelesítése sikertelen")
        frame = len(payload).to_bytes(4, "big") + payload
        sock.write(frame + mac(key, b"C" + challenge + frame))
        sock.flush()
        if read_exact(1) != b"1":
            raise ValueError("A Kapocs nem fogadta el az üzenetet")
        return True
    finally:
        sock.disconnectFromServer()


def listen(server, dispatch, rejected):
    path = str(directory() / "socket")
    server.removeServer(path)
    if not server.listen(path):
        raise OSError(server.errorString())
    key = new_key()
    alive = set()                    # az élő kapcsolatok: hivatkozás nélkül a szemétgyűjtő a kezelőjüket is elvinné, és az
                                     # üzenet válasz nélkül elveszne

    def incoming():
        conn = server.nextPendingConnection()
        if conn is None:
            return
        alive.add(conn)
        conn.disconnected.connect(lambda: alive.discard(conn))
        conn.setReadBufferSize(MAX_SIZE + 68)
        timer = QTimer(conn)
        timer.setSingleShot(True)
        timer.timeout.connect(conn.abort)
        conn.disconnected.connect(conn.deleteLater)
        timer.start(IDLE_MS)
        challenge = b""
        finished = False

        def receive():
            nonlocal challenge, finished
            if finished:
                return
            if not challenge:
                if conn.bytesAvailable() < 32:
                    return
                salt = secrets.token_bytes(32)
                challenge = bytes(conn.read(32)) + salt
                conn.write(salt + mac(key, b"S" + challenge))
                return
            if conn.bytesAvailable() < 4:
                return
            n = int.from_bytes(bytes(conn.peek(4)), "big")
            if 0 < n <= MAX_SIZE and conn.bytesAvailable() < n + 36:
                return
            finished = True
            if 0 < n <= MAX_SIZE:
                frame = bytes(conn.read(n + 4))
                if hmac.compare_digest(bytes(conn.read(32)), mac(key, b"C" + challenge + frame)):
                    conn.write(b"1")
                    conn.disconnectFromServer()
                    dispatch(frame[4:])
                    return
            conn.abort()
            rejected()

        conn.readyRead.connect(receive)
        receive()

    server.newConnection.connect(incoming)

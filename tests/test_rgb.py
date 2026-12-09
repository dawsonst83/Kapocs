"""RGB (OpenRGB SDK): az eszközleírás olvasása és a színsöprés egy kis kamu szerverrel."""
import socket
import struct
import threading


def _s(t):
    b = t.encode() + b"\0"
    return struct.pack("<H", len(b)) + b


def _controller(name, zones):
    """Eszközleírás a 0-s protokollváltozat szerint (ahogy az OpenRGB küldi)."""
    body = struct.pack("<i", 0) + _s(name) + _s("leírás") + _s("1.0") + _s("SN") + _s("I2C")
    body += struct.pack("<Hi", 2, 0)
    body += _s("Direct") + struct.pack("<iIIIIIIII", 0, 32, 0, 0, 0, 0, 0, 0, 0) + struct.pack("<H", 0)
    body += _s("Static") + struct.pack("<iIIIIIIII", 1, 64, 0, 0, 1, 1, 0, 0, 0) + struct.pack("<H", 1) + b"\1\2\3\0"
    body += struct.pack("<H", len(zones))
    for zn, n, matrix in zones:
        body += _s(zn) + struct.pack("<iIII", 1, 0, 100, n)
        if matrix:
            body += struct.pack("<HII", 2 * (n // 2), 2, n // 2) + struct.pack(f"<{n}I", *range(n))
        else:
            body += struct.pack("<H", 0)
    total = sum(n for _, n, _ in zones)
    body += struct.pack("<H", total) + b"".join(_s(f"LED {i}") + struct.pack("<I", i) for i in range(total))
    body += struct.pack("<H", total) + b"\0\0\0\0" * total
    return struct.pack("<I", len(body) + 4) + body


def test_eszkozleiras():
    from kapocs.rgb import parse_controller
    c = parse_controller(_controller("Alaplap", [("ARGB_V2_1", 12, False), ("I/O Cover", 6, False),
                                                 ("GPU", 8, True)]))
    assert c["name"] == "Alaplap" and c["leds"] == 26
    assert [(z["name"], z["start"], z["count"]) for z in c["zones"]] == [
        ("ARGB_V2_1", 0, 12), ("I/O Cover", 12, 6), ("GPU", 18, 8)]


def test_sopres():
    from kapocs.rgb import sweep_frame
    f = sweep_frame(10, 5, 2, (0, 0, 0), (200, 100, 0))
    assert f[0] == (200, 100, 0) and f[-1] == (0, 0, 0)           # eleje már új, vége még régi
    assert f[4] != f[0] and f[4] != f[-1]                           # közben lágy átmenet


def test_kapcsolat_es_frissites():
    from kapocs.rgb import OpenRGBClient
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    port = srv.getsockname()[1]
    got = []

    def serve():
        c, _ = srv.accept()
        buf = b""
        while True:
            while len(buf) < 16:
                x = c.recv(4096)
                if not x:
                    return
                buf += x
            _m, dev, pid, size = struct.unpack("<4sIII", buf[:16])
            while len(buf) < 16 + size:
                buf += c.recv(4096)
            data, buf = buf[16:16 + size], buf[16 + size:]
            if pid == 0:
                c.sendall(struct.pack("<4sIII", b"ORGB", 0, 0, 4) + struct.pack("<I", 1))
            elif pid == 1:
                blob = _controller("RAM", [("DRAM 1", 3, False)])
                c.sendall(struct.pack("<4sIII", b"ORGB", 0, 100, 0))     # kéretlen csomag közben
                c.sendall(struct.pack("<4sIII", b"ORGB", dev, 1, len(blob)) + blob)
            else:
                got.append((dev, pid, data))
    threading.Thread(target=serve, daemon=True).start()
    cl = OpenRGBClient(port=port)
    devs = cl.controllers()
    assert devs[0]["zones"][0]["count"] == 3
    cl.custom_mode(0)
    cl.update_zone(0, 0, [(255, 0, 0), (0, 255, 0), (0, 0, 255)])
    cl.load_profile("pezo")
    cl.close()
    import time
    time.sleep(0.2)
    pids = [p for _, p, _ in got]
    assert 50 in pids and 1100 in pids and 152 in pids
    upd = [d for _, p, d in got if p == 1051][0]
    assert struct.unpack_from("<IIH", upd) == (len(upd), 0, 3)
    assert upd[10:13] == b"\xff\0\0"

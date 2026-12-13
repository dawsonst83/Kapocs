"""Az élő chat titkosított Magic Wormhole-kapcsolata külön folyamatban."""
import json
import sys
import threading


MAX_RECORD = 65536
MAX_TEXT = 8000


def main():
    from twisted.internet import defer, reactor
    from wormhole import create
    from wormhole.cli.public_relay import RENDEZVOUS_RELAY

    def notify(**event):
        print(json.dumps(event, ensure_ascii=True), flush=True)

    @defer.inlineCallbacks
    def connect(first):
        session = None
        try:
            session = create("kapocs-live-chat-v1", RENDEZVOUS_RELAY, reactor)
            if first["code"]:
                session.set_code(first["code"])
            else:
                session.allocate_code()
                notify(event="code", code=(yield session.get_code()))
            yield session.get_verifier()

            def read_outbound():
                while line := sys.stdin.buffer.readline(MAX_RECORD + 1):
                    if len(line) > MAX_RECORD:
                        break
                    reactor.callFromThread(session.send_message, line.rstrip(b"\n"))
                reactor.callFromThread(disconnect)

            def disconnect():
                session.close().addBoth(lambda _: reactor.stop() if reactor.running else None)

            threading.Thread(target=read_outbound, daemon=True).start()
            notify(event="connected")
            while True:
                data = yield session.get_message()
                if len(data) <= MAX_RECORD:
                    try:
                        packet = json.loads(data)
                    except (ValueError, UnicodeError):
                        continue
                    if isinstance(packet, dict):
                        notify(event="packet", packet=packet)
        except Exception:
            notify(event="closed")
        finally:
            if session is not None:
                session.close().addErrback(lambda _: None)
            if reactor.running:
                reactor.stop()

    first = json.loads(sys.stdin.buffer.readline(MAX_RECORD + 1))
    reactor.callWhenRunning(connect, first)
    reactor.run()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print('{"event":"closed"}', flush=True)

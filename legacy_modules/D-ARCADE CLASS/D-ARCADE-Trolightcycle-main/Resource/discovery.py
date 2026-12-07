"""LAN game browser: the browser broadcasts a question, every host answers."""
import json, random, socket, time

PORT = 50778
QUESTION = b"DLIGHTCYCLE?1"


def _socket():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setblocking(False)
    return s


def _drain(s, limit=40):
    for _ in range(limit):
        try:
            yield s.recvfrom(1024)
        except BlockingIOError:
            return
        except OSError:                      # e.g. Windows "connection reset" on UDP
            continue


class Responder:
    def __init__(self):
        self.id, self.sock = random.getrandbits(32), _socket()
        try:
            self.sock.bind(("", PORT))
        except OSError as err:
            print(f"Game will not be listed, UDP {PORT} unavailable: {err}")

    def poll(self, info):
        for data, address in _drain(self.sock):
            if data == QUESTION:
                try:
                    self.sock.sendto(json.dumps({**info, "id": self.id}).encode(), address)
                except OSError:
                    pass

    def close(self):
        self.sock.close()


class Browser:
    def __init__(self):
        self.sock, self.found, self.asked = _socket(), {}, 0.0
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

    def poll(self, clean):
        """Returns the games heard from recently, oldest first."""
        now = time.monotonic()
        if now - self.asked > 1.0:
            self.asked = now
            for target in ("255.255.255.255", "127.0.0.1"):
                try:
                    self.sock.sendto(QUESTION, (target, PORT))
                except OSError:
                    pass
        for data, (ip, _) in _drain(self.sock):
            try:
                m = json.loads(data)
                key = int(m["id"])
                game = {"ip": ip, "port": int(m["port"]), "host": clean(m["host"]) or "HOST",
                        "mode": str(m["mode"])[:12], "players": int(m["players"]), "seen": now}
            except (ValueError, KeyError, TypeError, RecursionError):
                continue
            if not 0 < game["port"] < 65536:
                continue
            old = self.found.get(key)
            if old and ip.startswith("127.") and not old["ip"].startswith("127."):
                game["ip"] = old["ip"]              # prefer the network address
            if len(self.found) < 50 or old:
                self.found[key] = game
        self.found = {k: g for k, g in self.found.items() if now - g["seen"] < 3.5}
        return list(self.found.values())

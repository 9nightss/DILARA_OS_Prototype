"""LAN play over TCP. The host runs all the rules; the others send key presses
and draw what the host reports. Messages are one JSON object per line.
For trusted home / office networks only: there is no password or encryption."""
import json, socket
import pygame
import discovery

MAX_BUFFER = 4_000_000
STATE = ("name", "alive", "y", "shield", "boost", "points", "kills", "alive_time", "cooldown")


class Link:
    def __init__(self, sock):
        sock.setblocking(False)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock, self.inbox, self.outbox, self.open = sock, b"", b"", True

    def send(self, msg):
        self.outbox += json.dumps(msg, separators=(",", ":")).encode() + b"\n"
        self.pump()

    def pump(self):
        try:
            while self.open and self.outbox:
                self.outbox = self.outbox[self.sock.send(self.outbox):]
        except BlockingIOError:
            pass
        except OSError:
            self.close()
        if len(self.outbox) > MAX_BUFFER:
            self.close()

    def receive(self):
        self.pump()
        try:
            while self.open:
                data = self.sock.recv(65536)
                if not data:
                    self.close()
                    break
                self.inbox += data
                if len(self.inbox) > MAX_BUFFER:
                    self.close()
        except BlockingIOError:
            pass
        except OSError:
            self.close()
        *lines, self.inbox = self.inbox.split(b"\n")
        out = []
        for line in lines:
            try:
                msg = json.loads(line)
                if isinstance(msg, dict):
                    out.append(msg)
            except (ValueError, RecursionError):
                self.close()
        return out

    def close(self):
        self.open = False
        self.sock.close()


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))          # no packet is sent
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def make(t):
    """Build the host and client game classes around the tron3d module `t`."""
    core, modes = t.core, t.modes
    names = ("up", "down", "left", "right")

    class NetBase(t.Game):
        net = True

        def action_for(self, k):
            action = next((a for a in names if self.keys[a] == k), None)
            if action:
                return {"t": "steer", "a": action, "rel": self.relative()}
            if k == self.keys["jump"]:
                return {"t": "jump"}
            if pygame.K_1 <= k <= pygame.K_9:
                return {"t": "use", "i": k - pygame.K_1}

        def konami(self, key):
            return False                            # no god mode over the network

        def relative(self):
            return t.CAMS[self.mode] == "CHASE"

    class Host(NetBase):
        def __init__(self, port):
            self.open_server(port)
            super().__init__()

        def open_server(self, port):
            server = socket.create_server(("", port))
            server.setblocking(False)
            self.server, self.port = server, port
            self.responder = discovery.Responder()
            self.links, self.seats, self.sent = [], [], []
            self.address = f"{local_ip()}  port {port}"
            self.lobby = True

        @classmethod
        def enter(cls, game, port):
            """Turn the running game into a host (from the LAN page)."""
            before = game.__class__
            game.__class__ = cls
            try:
                game.open_server(port)
            except OSError:
                game.__class__ = before
                raise
            game.god = False
            game.reset()

        def roster(self):
            mode = modes.MODES[t.MATCH["mode"]]
            if mode == "NORMAL":
                mode = "PVP"
            humans = max(2, 1 + len(self.links))
            bots = min(t.MATCH["bots"], 10 - humans) if mode == "POWER PLAY" else 0
            return mode, humans, bots

        def reset(self):
            self.links = [l for l in self.links if l.open]
            self.lobby = not self.links
            super().reset()
            for seat, link in enumerate(self.links, 1):
                self.players[seat].name = getattr(link, "name", f"P{seat + 1}")
            self.real_humans, self.humans = self.humans, 1       # one view per PC
            self.seats = list(self.links)
            self.sent = [(0, None)] * len(self.players)
            for seat, link in enumerate(self.seats, 1):
                link.send({"t": "start", "you": seat, "mode": 2 if self.power else 1,
                           "humans": self.real_humans, "bots": len(self.players) - self.real_humans,
                           "speed": core.TICK_RATE})
            self.broadcast()

        def player_key(self, k):
            msg = self.action_for(k)
            if msg:
                self.apply(0, msg)

        def rename(self, link, msg):
            if msg.get("t") != "name":
                return False
            link.name = t.clean_name(msg.get("name", "")) or "PLAYER"
            if link in self.seats:
                self.players[self.seats.index(link) + 1].name = link.name
            return True

        def apply(self, seat, msg):
            if self.over or self.lobby or seat >= len(self.players):
                return
            p = self.players[seat]
            if msg.get("t") == "steer" and msg.get("a") in names:
                a = msg["a"]
                last = p.input_queue[-1] if p.input_queue else p.direction
                if msg.get("rel"):
                    turn = {"left": core.turn_left, "right": core.turn_right}.get(a)
                    if turn and len(p.input_queue) < core.INPUT_QUEUE_SIZE:
                        p.input_queue.append(turn(last))
                else:
                    d = core.Direction[a.upper()]
                    if d != last and not d.is_opposite(last):
                        p.input_queue.append(d)
            elif msg.get("t") == "jump" and self.power:
                modes.jump(core, p)
            elif msg.get("t") == "use" and self.power and type(msg.get("i")) is int and 0 <= msg["i"] < 9:
                modes.use(core, p, msg["i"])

        def broadcast(self):
            state = []
            for i, p in enumerate(self.players):
                count, last = self.sent[i]
                order = p.trail_order
                keep = count and len(order) >= count and order[count - 1] == last
                entry = {n: getattr(p, n) for n in STATE}
                entry.update(pos=p.pos, dir=p.direction.name, reset=not keep, add=order[count if keep else 0:],
                             addy=p.trail_ys[count if keep else 0:])
                self.sent[i] = (len(order), order[-1] if order else None)
                state.append(entry)
            for link in self.seats:
                link.send({"t": "tick", "p": state, "over": self.over, "result": self.result})

        def update(self, dt):
            self.responder.poll({"host": t.PROFILE["name"], "port": self.port,
                                 "mode": "POWER PLAY" if self.power else "PVP",
                                 "players": 1 + sum(l.open for l in self.links)})
            try:
                while len(self.links) < 9:
                    self.links.append(Link(self.server.accept()[0]))
                    if self.lobby:
                        self.reset()
            except (BlockingIOError, OSError):
                pass
            for seat, link in enumerate(self.seats, 1):
                for msg in link.receive():
                    if not self.rename(link, msg):
                        self.apply(seat, msg)
                if not link.open and self.players[seat].alive:
                    self.players[seat].alive = False
                    self.players[seat].derez()
            for link in self.links:
                if link not in self.seats:
                    for msg in link.receive():          # late joiners wait for the next round
                        self.rename(link, msg)
            if self.lobby:
                return
            before = self.ticks
            super().update(dt)
            self.entry = False
            if self.ticks != before:
                self.broadcast()

        def net_overlay(self, o):
            if self.lobby:
                o.text(f"HOSTING ON {self.address}", 150, big=True)
                o.text("Waiting for a player to join...", 205)
            else:
                waiting = len([l for l in self.links if l.open and l not in self.seats])
                note = f"   +{waiting} joining next round" if waiting else ""
                o.text(f"HOST {self.address}   PLAYERS {1 + len(self.seats)}{note}", 40, 16)

    class Client(NetBase):
        def __init__(self, ip, port):
            link = Link(socket.create_connection((ip, port), timeout=5))
            self.link, self.started = link, False
            super().__init__()
            self.greet()

        def greet(self):
            self.saved = (core.TICK_RATE, dict(t.MATCH))
            self.link.send({"t": "name", "name": t.PROFILE["name"]})

        @classmethod
        def enter(cls, game, ip, port):
            link = Link(socket.create_connection((ip, port), timeout=3))
            game.__class__ = cls
            game.link, game.started, game.god = link, False, False
            game.greet()
            game.reset()

        def roster(self):
            if not self.started:
                return "PVP", 2, 0                       # placeholder behind the lobby text
            return modes.MODES[t.MATCH["mode"]], t.MATCH["humans"], t.MATCH["bots"]

        def reset(self):
            pads, self.pads = self.pads, [None] * 10     # never cap the host's player count
            super().reset()
            self.pads, self.humans = pads, 1

        def on_key(self, e):
            quote = e.unicode == '"' or e.key in (pygame.K_QUOTEDBL, pygame.K_F1)
            if self.menu:
                n = len(t.ACTIONS)
                if e.key == pygame.K_RETURN and not self.waiting and n <= self.sel <= n + 4:
                    self.notice = "Only the host can change the match"
                    return
                super().on_key(e)
            elif quote:
                self.menu = True
            elif self.screen:
                super().on_key(e)
            elif e.key == pygame.K_ESCAPE:
                self.lan.open()
            elif e.key == self.keys["restart"]:
                return                                   # the host restarts rounds
            elif e.key in (self.keys[a] for a in ("cam_next", "cam_reset", "music", "minimap")):
                super().on_key(e)
            elif self.started and not self.over:
                msg = self.action_for(e.key)
                if msg:
                    self.link.send(msg)

        def on_pad(self, e):
            pass

        def handle(self, msg):
            if msg["t"] == "start":
                t.MATCH.update(mode=msg["mode"], humans=msg["humans"], bots=msg["bots"])
                core.TICK_RATE = msg["speed"]
                self.started, self.local = True, msg["you"]
                self.reset()
                return
            for i, (p, s) in enumerate(zip(self.players, msg["p"])):
                was, trail, old_y = p.alive, list(p.trail_order), p.y
                for n in STATE:
                    setattr(p, n, t.clean_name(s[n]) if n == "name" else s[n])
                p.y_prev = old_y
                p.pos, p.direction = tuple(s["pos"]), core.Direction[s["dir"]]
                if s["reset"]:
                    p.trail.clear(); p.trail_order.clear(); p.trail_ys = []
                added = [tuple(c) for c in s["add"]]
                p.trail.update(added); p.trail_order.extend(added); p.trail_ys.extend(s["addy"])
                if was and not p.alive:
                    t.explode(self.shards, p, trail, t.COLORS[i])
            self.over, self.result = msg["over"], msg["result"]
            self.score = self.players[self.local].points
            self.acc = 0.0

        def update(self, dt):
            for msg in self.link.receive():
                try:
                    self.handle(msg)
                except (KeyError, ValueError, TypeError, IndexError) as err:
                    print(f"Bad message from host: {err!r}")
                    self.link.close()
                    break
            cfg = self.cams[t.CAMS[self.mode]]
            if not self.menu:
                held = pygame.key.get_pressed()
                axis = lambda a, b: int(held[self.keys[a]]) - int(held[self.keys[b]])
                cfg[0] = (cfg[0] + axis("rot_right", "rot_left") * 90 * dt * t.turn_k()) % 360
                cfg[1] = min(89, max(8, cfg[1] + axis("pitch_up", "pitch_down") * 45 * dt * t.turn_k()))
                cfg[2] = min(300, max(5, cfg[2] + axis("zoom_out", "zoom_in") * 60 * dt))
            for shard in self.shards:
                shard.update(dt)
            self.shards = [x for x in self.shards if x.life > 0]
            if self.started and not self.over:
                self.acc = min(self.acc + dt, 1 / core.TICK_RATE)

        def net_overlay(self, o):
            if not self.link.open:
                o.text("CONNECTION TO HOST LOST - press ESC", 330, big=True, color=(255, 90, 70))
            elif not self.started:
                o.text("CONNECTED - waiting for the next round", 150, big=True)
            else:
                o.text(f"YOU ARE {self.players[self.local].name} (P{self.local + 1})", 40, 16, self.players[self.local].color)

        def run(self):
            try:
                super().run()
            finally:
                self.link.close()

        def save_before_exit(self):
            core.TICK_RATE = self.saved[0]
            t.MATCH.clear(); t.MATCH.update(self.saved[1])

    def leave(game):
        """Stop hosting or disconnect, and become an ordinary game again."""
        if isinstance(game, Host):
            for link in game.links:
                link.close()
            game.server.close()
            game.responder.close()
        elif isinstance(game, Client):
            game.link.close()
            game.save_before_exit()
        game.__class__ = t.Game
        game.local = 0
        game.reset()
        game.front.in_progress = False

    return Host, Client, leave

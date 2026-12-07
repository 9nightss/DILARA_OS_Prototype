"""Main menu and info screen. Drawn over the same rotating disk as the settings."""
import pygame

INFO = [
    "MODES",
    "  NORMAL       You against 3 AI. The only mode with a leaderboard.",
    "  PVP          Humans only, 2-10 players.",
    "  POWER PLAY   100 points a second, 500 a kill, a new ability every {N}.",
    "ABILITIES (keys 1-9; jump has its own key, SPACE by default)",
    "  1 Boost 5s   2 Jump   3 Double jump (passive)   4 Air turn (passive)",
    "  5 All boost  6 All jump  7 Shield 5s  8 Brake  9 Purge trail",
    "  A jump is an arc, max 2 per flight. Your wall rises with you:",
    "  clear walls from above, or drive under a jump arch.",
    "SHARED PC (steer  /  next ability, use, jump)",
    "  P1  your bound keys  /  1-9, jump key",
    "  P2  arrows           /  Right Shift, Right Ctrl, Enter",
    "  P3  T F G H          /  V, B, Y",
    "  P4  Numpad 8 4 5 6   /  Numpad 7, 9, 0",
    "  P5+ gamepad D-pad    /  LB, A, B",
    "LAN",
    "  Open LAN in the main menu. The tutorial there explains it.",
]


class FrontEnd:
    def __init__(self, game, t):
        self.g, self.t = game, t
        self.sel, self.editing, self.in_progress = 0, False, False

    def rows(self):
        m, modes = self.t.MATCH, self.t.modes
        mode = modes.MODES[m["mode"]]
        rows = [("resume", "RESUME")] if self.in_progress else []
        rows += [("play", "NEW GAME"), ("mode", f"MODE      {mode}")]
        if mode != "NORMAL":
            humans = max(2, m["humans"]) if mode == "PVP" else m["humans"]
            rows.append(("humans", f"HUMANS    {humans}"))
        if mode == "POWER PLAY":
            rows.append(("bots", f"AI        {m['bots']}"))
        name = self.t.PROFILE["name"] + ("_" if self.editing else "")
        return rows + [("name", f"NAME      {name}"), ("lan", "LAN"), ("settings", "SETTINGS"),
                       ("info", "INFO"), ("quit", "QUIT")]

    def open(self, in_progress):
        self.g.screen, self.sel, self.editing = "main", 0, False
        self.in_progress = in_progress

    def key(self, e):
        g, t, k = self.g, self.t, e.key
        if g.screen == "lan":
            g.lan.key(e)
            return
        if g.screen == "info":
            if k in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_BACKSPACE):
                g.screen = "main"
            return
        if self.editing:
            name = t.PROFILE["name"]
            if k in (pygame.K_RETURN, pygame.K_ESCAPE):
                self.editing = False
                t.PROFILE["name"] = name or "PLAYER"
                g.players[0].name = t.PROFILE["name"]
                g.save()
            elif k == pygame.K_BACKSPACE:
                t.PROFILE["name"] = name[:-1]
            else:
                t.PROFILE["name"] = t.clean_name(name + e.unicode)
            return
        rows = self.rows()
        self.sel %= len(rows)
        if e.unicode == '"' or k in (pygame.K_QUOTEDBL, pygame.K_F1):
            g.menu = True
        elif k in (pygame.K_UP, pygame.K_DOWN):
            self.sel = (self.sel + (1 if k == pygame.K_DOWN else -1)) % len(rows)
        elif k == pygame.K_ESCAPE:
            if self.in_progress:
                g.screen = None
        elif k in (pygame.K_RETURN, pygame.K_LEFT, pygame.K_RIGHT):
            self.choose(rows[self.sel][0], -1 if k == pygame.K_LEFT else 1, k == pygame.K_RETURN)

    def choose(self, item, step, enter):
        g, m = self.g, self.t.MATCH
        if item in ("mode", "humans", "bots"):
            if item == "mode":
                m["mode"] = (m["mode"] + step) % len(self.t.modes.MODES)
            elif item == "humans":
                low = 2 if self.t.modes.MODES[m["mode"]] == "PVP" else 1
                m["humans"] = low + (max(low, m["humans"]) - low + step) % (11 - low)
            else:
                m["bots"] = (m["bots"] + step) % (11 - m["humans"])
            m["bots"] = min(m["bots"], 10 - m["humans"])
            self.in_progress = False                    # the old round no longer matches
            g.save()
            g.reset()
        elif not enter:
            return
        elif item == "resume":
            g.screen = None
        elif item == "play":
            g.reset()
            g.screen = None
        elif item == "name":
            self.editing = True
        elif item == "lan":
            g.lan.open()
        elif item == "settings":
            g.menu = True
        elif item == "info":
            g.screen = "info"
        elif item == "quit":
            g.running = False

    def draw(self, o):
        if self.g.screen == "lan":
            self.g.lan.draw(o)
            return
        red, pale = (255, 80, 60), (200, 235, 245)
        if self.g.screen == "info":
            o.surf.fill((0, 3, 8, 200))
            o.text("INFO", 36, 60, big=True)
            for i, line in enumerate(INFO):
                o.text(line.replace("{N}", str(self.t.modes.UNLOCK_EVERY)), 110 + i * 31, 60,
                       red if not line.startswith(" ") else pale)
            o.text("ESC or click to go back", 660, 60)
            return
        o.text("D-ARCADE", 60, 50, (120, 220, 255), big=True)
        o.text("LIGHTCYCLE", 105, 50, red, big=True)
        rows = self.rows()
        self.sel %= len(rows)
        for i, (_, label) in enumerate(rows):
            o.text(("> " if i == self.sel else "  ") + label, 190 + i * 42, 50, red if i == self.sel else pale)
        humans = self.g.humans
        wanted = self.t.MATCH["humans"]
        if len(rows) and self.t.MATCH["mode"] and wanted > humans:
            o.text(f"Only {humans} control seats here: connect gamepads or play over LAN", 625, 50, (255, 200, 90))
        hint = "type a name, ENTER to confirm" if self.editing else "UP/DOWN select   LEFT/RIGHT change   ENTER confirm   or click"
        o.text(hint, 660, 50)

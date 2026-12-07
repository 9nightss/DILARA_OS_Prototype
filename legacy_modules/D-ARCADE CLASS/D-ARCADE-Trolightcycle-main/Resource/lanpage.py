"""The LAN page: list of active games with Host, Join, Cancel and Tutorial."""
import pygame
import discovery, net

BUTTONS = ["HOST", "JOIN", "CANCEL", "TUTORIAL"]
TUTORIAL = [
    "HOSTING",
    "  Press HOST. Your game appears in the list on other PCs.",
    "  Pick the mode first in the main menu, or in settings while hosting.",
    "  The first round starts when someone joins. Press R for the next round.",
    "JOINING",
    "  Select a game in the list and press JOIN.",
    "  Not listed? Type the host's address, then press JOIN.",
    "WHILE PLAYING",
    "  ESC returns to this page. CANCEL stops hosting or leaves the game.",
    "IF IT FAILS",
    "  Allow Python through the firewall for private networks:",
    "  TCP 50777 and UDP 50778 on the host.",
    "  All PCs need the same network and the same game version.",
    "  Use only networks you trust: there is no password.",
]


class LanPage:
    def __init__(self, game, t):
        self.g, self.t = game, t
        self.classes = net.make(t)
        self.browser, self.games = None, []
        self.row, self.button, self.address, self.message = 0, 1, "", ""
        self.tutorial = False

    def open(self):
        self.g.screen, self.tutorial = "lan", False
        if not self.browser:
            try:
                self.browser = discovery.Browser()
            except OSError as err:
                self.message = f"Cannot search the network: {err}"

    def poll(self):
        if self.browser:
            self.games = self.browser.poll(self.t.clean_name)
            self.row = min(self.row, max(0, len(self.games) - 1))

    # -- actions ----------------------------------------------------------------
    def press(self, name):
        g = self.g
        self.message = ""
        if name == "TUTORIAL":
            self.tutorial = True
        elif name == "CANCEL":
            if g.net:
                self.classes[2](g)
                self.message = "Disconnected"
            else:
                self.address = ""
                g.screen = "main"
        elif g.net:
            self.message = "Press CANCEL first"
        elif name == "HOST":
            try:
                self.classes[0].enter(g, 50777)
                g.screen = None
            except OSError as err:
                self.message = f"Cannot host: {err}"
        elif name == "JOIN":
            if self.address:
                host, _, port = self.address.partition(":")
                port = int(port) if port.isdigit() else 50777
            elif self.games:
                host, port = self.games[self.row]["ip"], self.games[self.row]["port"]
            else:
                self.message = "Select a game or type an address"
                return
            try:
                self.classes[1].enter(g, host, port)
                g.screen = None
            except (OSError, ValueError, OverflowError) as err:
                self.message = f"Cannot join: {err}"

    # -- input ------------------------------------------------------------------
    def key(self, e):
        g, k = self.g, e.key
        if self.tutorial:
            if k in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_BACKSPACE):
                self.tutorial = False
        elif k == pygame.K_ESCAPE:
            g.screen = None if g.net else "main"
        elif k in (pygame.K_LEFT, pygame.K_RIGHT):
            self.button = (self.button + (1 if k == pygame.K_RIGHT else -1)) % len(BUTTONS)
        elif k in (pygame.K_UP, pygame.K_DOWN) and self.games:
            self.row = (self.row + (1 if k == pygame.K_DOWN else -1)) % len(self.games)
            self.address = ""
        elif k == pygame.K_RETURN:
            self.press(BUTTONS[self.button])
        elif k == pygame.K_BACKSPACE:
            self.address = self.address[:-1]
        elif e.unicode and e.unicode in "0123456789.:" and len(self.address) < 21:
            self.address += e.unicode

    @staticmethod
    def button_rect(i):
        return pygame.Rect(60 + i * 250, 570, 220, 52)

    @staticmethod
    def row_rect(i):
        return pygame.Rect(60, 180 + i * 34, 970, 32)

    def click(self, pos):
        if self.tutorial:
            self.tutorial = False
            return
        for i, name in enumerate(BUTTONS):
            if self.button_rect(i).collidepoint(pos):
                self.button = i
                self.press(name)
                return
        for i in range(min(9, len(self.games))):
            if self.row_rect(i).collidepoint(pos):
                self.row, self.button, self.address = i, 1, ""

    # -- drawing ----------------------------------------------------------------
    def draw(self, o):
        red, pale, dim = (255, 80, 60), (200, 235, 245), (120, 140, 150)
        o.surf.fill((0, 3, 8, 195))
        if self.tutorial:
            o.text("LAN TUTORIAL", 36, 60, big=True)
            for i, line in enumerate(TUTORIAL):
                o.text(line, 110 + i * 34, 60, pale if line.startswith(" ") else red)
            o.text("ESC back", 660, 60)
            return
        o.text("LAN GAMES", 60, 60, big=True)
        for col, label in ((0, "HOST"), (260, "ADDRESS"), (560, "MODE"), (800, "PLAYERS")):
            o.text(label, 140, 70 + col, dim)
        if not self.games:
            o.text("Searching for games...", 186, 70, dim)
        top = max(0, self.row - 8)
        for i, game in enumerate(self.games[top:top + 9]):
            r, chosen = self.row_rect(i), top + i == self.row and not self.address
            if chosen:
                o.surf.fill((80, 20, 15, 220), r)
            for col, value in ((0, game["host"]), (260, f"{game['ip']}:{game['port']}"),
                               (560, game["mode"]), (800, f"{game['players']}/10")):
                o.text(value, r.y + 5, 70 + col, pale)
        o.text(f"DIRECT ADDRESS: {self.address}_", 505, 60, pale)
        for i, name in enumerate(BUTTONS):
            r = self.button_rect(i)
            off = (name in ("HOST", "JOIN") and self.g.net)
            colour = dim if off else red if i == self.button else (110, 200, 230)
            o.surf.fill((0, 12, 22, 235), r)
            pygame.draw.rect(o.surf, colour, r, 2)
            o.text(name, r.y + 14, r.x + 24, colour)
        o.text(self.message or ("Connected: ESC returns to the game" if self.g.net else
                                "ARROWS select   ENTER press   or use the mouse"), 660, 60)

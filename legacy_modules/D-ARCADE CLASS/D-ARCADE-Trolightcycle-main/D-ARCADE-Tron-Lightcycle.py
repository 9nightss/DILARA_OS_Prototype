import importlib.util, json, math, os, random, re, sys
import pygame
from OpenGL.GL import *
from OpenGL.GLU import gluPerspective, gluLookAt

HERE = os.path.dirname(os.path.abspath(__file__))
LEGACY_DIR = os.path.join(HERE, "Legacy")
MODELS_DIR = os.path.join(HERE, "Models")
RESOURCE_DIR = os.path.join(HERE, "Resource")
sys.path.insert(0, RESOURCE_DIR)
import ai, frontend, gridfont, lanpage, mesh, modes, music, scenery
spec = importlib.util.spec_from_file_location("core", os.path.join(LEGACY_DIR, "D-ARCADE-Tron-Lightcycle.py"))
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)
core.HIGHSCORE_FILE = os.path.join(HERE, "highscores.csv")

W, H = 1280, 720
core.GRID_W, core.GRID_H = 160, 120          # 4x the original area
core.GRID_N = core.GRID_W * core.GRID_H
core.NEIGHBORS = core._build_neighbor_table()
StyledAI = ai.make_ai(core)
SPEEDS = [18, 24, 30, 36]                     # moves per second; the original was 15
KONAMI = [pygame.K_UP, pygame.K_UP, pygame.K_DOWN, pygame.K_DOWN, pygame.K_LEFT,
          pygame.K_RIGHT, pygame.K_LEFT, pygame.K_RIGHT, pygame.K_b, pygame.K_a]
GOLD = (255, 215, 60)
GW, GH = core.GRID_W, core.GRID_H
D = core.Direction
SETTINGS_FILE = os.path.join(HERE, "settings.json")
MODEL_FILES = ["lightcycle.obj", "lightcycle.stl", "lightcycle.STL"]  # first one found is used
MODEL_YAW = 0           # set to 180 if the model drives backwards, 90 / -90 if sideways
# Legacy: white-cyan user vs. Ares: reds and ambers
COLORS = [(0.35, 0.9, 1.0), (1.0, 0.12, 0.08), (1.0, 0.45, 0.05), (0.85, 0.05, 0.25),
          (0.3, 1.0, 0.45), (0.65, 0.35, 1.0), (1.0, 0.95, 0.25), (0.2, 0.45, 1.0),
          (1.0, 0.5, 0.8), (0.75, 0.75, 0.75)]
CAMS = ["CHASE", "ORBIT", "TOP"]

ACTIONS = [("up", "Steer up (orbit/top)"), ("down", "Steer down (orbit/top)"),
           ("left", "Turn left"), ("right", "Turn right"),
           ("jump", "Jump (Power Play)"),
           ("cam_next", "Switch camera"), ("rot_left", "Rotate camera left"),
           ("rot_right", "Rotate camera right"), ("pitch_up", "Camera angle up"),
           ("pitch_down", "Camera angle down"), ("zoom_in", "Zoom in"),
           ("zoom_out", "Zoom out"), ("cam_reset", "Reset camera"),
           ("restart", "Restart round"), ("minimap", "Toggle minimap"), ("music", "Toggle music")]
DEFAULT_KEYS = dict(zip([a for a, _ in ACTIONS], [
    "w", "s", "a", "d", "space", "c", "j", "l", "i", "k", "=", "-", "0", "r", "m", "n"]))
DEFAULT_CAM = {"CHASE": [0, 17, 11], "ORBIT": [0, 15, 165], "TOP": [0, 89, 150]}  # yaw, pitch, distance


def load_match():
    match = {"mode": 0, "humans": 2, "bots": 2}
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            match.update({k: int(v) for k, v in json.load(f)["match"].items() if k in match})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    match["mode"] %= len(modes.MODES)
    match["humans"] = min(10, max(1, match["humans"]))
    match["bots"] = min(10 - match["humans"], max(0, match["bots"]))
    return match


MATCH = {}                     


PROFILE = {"name": "PLAYER"}


def clean_name(value):
    return "".join(c for c in str(value).upper() if c.isascii() and c.isalnum())[:core.MAX_NAME_LEN]


def load_name():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return clean_name(json.load(f)["name"]) or "PLAYER"
    except (OSError, ValueError, KeyError, TypeError):
        return "PLAYER"


def load_speed():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            v = json.load(f)["speed"]
        return v if v in SPEEDS else 24
    except (OSError, ValueError, KeyError, TypeError):
        return 24


# turn response: camera follow speed, manual camera rotation and how many turns can be buffered
TURN_LEVELS = [("LOW", 1.0, 2), ("MEDIUM", 1.8, 2), ("HIGH", 3.0, 3), ("MAX", 5.0, 3)]
TURN = {"level": 1}


def turn_k():
    return TURN_LEVELS[TURN["level"]][1]


def apply_turn(players=()):
    core.INPUT_QUEUE_SIZE = TURN_LEVELS[TURN["level"]][2]
    for p in players:
        p.input_queue = core.deque(p.input_queue, maxlen=core.INPUT_QUEUE_SIZE)


def load_turn():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            v = int(json.load(f)["turn"])
        return v if 0 <= v < len(TURN_LEVELS) else 1
    except (OSError, ValueError, KeyError, TypeError):
        return 1


def load_settings():
    keys = {a: pygame.key.key_code(n) for a, n in DEFAULT_KEYS.items()}
    cams, mode = {k: v[:] for k, v in DEFAULT_CAM.items()}, 0
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            s = json.load(f)
        if s.get("version") != 2:
            raise ValueError("old settings")
        keys.update({a: int(k) for a, k in s["keys"].items() if a in keys})
        for k in cams:
            cams[k] = [float(v) for v in s["cams"][k]]
        mode = int(s["mode"]) % len(CAMS)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return keys, cams, mode


def save_settings(keys, cams, mode):
    speed = core.TICK_RATE
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({"version": 2, "match": MATCH, "name": PROFILE["name"], "speed": speed, "turn": TURN["level"], "keys": keys, "cams": cams, "mode": mode}, f, indent=1)
    except OSError:
        pass


# -- primitives --------------------------------------------------------------
def quad(color, alpha, *pts):
    glColor4f(*color, alpha)
    for p in pts:
        glVertex3f(*p)


def box(x0, y0, z0, x1, y1, z1, color, alpha=1.0):
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    glBegin(GL_QUADS)
    for f, k in (((0, 1, 3, 2), .6), ((4, 6, 7, 5), .6), ((2, 3, 7, 6), 1.0),
                 ((0, 4, 5, 1), .3), ((0, 2, 6, 4), .8), ((1, 5, 7, 3), .8)):
        quad(tuple(c * k for c in color), alpha, *[v[i] for i in f])
    glEnd()


def edges(x0, y0, z0, x1, y1, z1, color, width=1.5):
    glLineWidth(width)
    glColor4f(*color, 1)
    glBegin(GL_LINES)
    for y in (y0, y1):
        for a, b in (((x0, z0), (x1, z0)), ((x1, z0), (x1, z1)), ((x1, z1), (x0, z1)), ((x0, z1), (x0, z0))):
            glVertex3f(a[0], y, a[1]); glVertex3f(b[0], y, b[1])
    for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1)):
        glVertex3f(x, y0, z); glVertex3f(x, y1, z)
    glEnd()


# -- static arena (hybrid: authored structures + seeded procedural skyline) ---
def skyline(gw, gh):
    """Building sites (x, z, size, height). The ring starts 35 units beyond the
    arena's corners, so it clears the walls at every map size."""
    inner = math.hypot(gw / 2, gh / 2) + 35
    rng = random.Random(7)
    sites = []
    for _ in range(int(260 * math.sqrt(gw * gh / (160 * 120)))):
        a, r = rng.uniform(0, math.tau), rng.uniform(inner, inner + 135)
        sites.append((gw / 2 + math.cos(a) * r, gh / 2 + math.sin(a) * r,
                      rng.uniform(2, 7), rng.uniform(4, 22)))
    return sites, inner


def build_arena():
    lst = glGenLists(1)
    glNewList(lst, GL_COMPILE)
    box(0, -.3, 0, GW, -.05, GH, (.012, .02, .032))
    glLineWidth(1)
    glBegin(GL_LINES)
    for x in range(0, GW + 1, 4):
        glColor4f(.07, .2, .28, 1); glVertex3f(x, 0, 0); glVertex3f(x, 0, GH)
    for z in range(0, GH + 1, 4):
        glColor4f(.07, .2, .28, 1); glVertex3f(0, 0, z); glVertex3f(GW, 0, z)
    glEnd()
    white, red = (.6, .9, 1.0), (1.0, .1, .05)
    for b in ((-1, 0, -1, GW + 1, 1.2, 0), (-1, 0, GH, GW + 1, 1.2, GH + 1),
              (-1, 0, 0, 0, 1.2, GH), (GW, 0, 0, GW + 1, 1.2, GH)):
        box(*b, (.025, .035, .05)); edges(*b, white)
    for x in (-4, GW + 2):                       # corner pylons
        for z in (-4, GH + 2):
            accent = white if x < 0 else red
            box(x, 0, z, x + 2, 16, z + 2, (.03, .035, .05)); edges(x, 0, z, x + 2, 16, z + 2, accent)
            box(x + .8, 16, z + .8, x + 1.2, 26, z + 1.2, accent)
    sites, inner = skyline(GW, GH)
    for x, z, s, h in sites:                     # distant skyline
        accent = red if x > GW / 2 else (.2, .7, .9)
        box(x, -.3, z, x + s, h, z + s, (.012, .014, .022))
        edges(x, -.3, z, x + s, h, z + s, tuple(c * .45 for c in accent), 1)
    for y, rad, col in ((70, inner - 10, red), (76, inner + 1, white)):   # sky rings
        glLineWidth(3); glColor4f(*col, 1); glBegin(GL_LINE_LOOP)
        for i in range(96):
            a = i / 96 * math.tau
            glVertex3f(GW / 2 + math.cos(a) * rad, y, GH / 2 + math.sin(a) * rad)
        glEnd()
    glEndList()
    return lst


# -- meshes -------------------------------------------------------------------
def wheel(x, color):
    """Hubless wheel in the X/Y plane, centred at (x, .55)."""
    n, ro, ri, t = 20, .55, .34, .22
    pt = lambda i, r, z: (x + math.cos(i / n * math.tau) * r, .55 + math.sin(i / n * math.tau) * r, z)
    glBegin(GL_QUADS)
    for i in range(n):
        quad((.05, .06, .08), 1, pt(i, ro, -t), pt(i + 1, ro, -t), pt(i + 1, ro, t), pt(i, ro, t))
        for z in (-t, t):
            quad((.03, .035, .05), 1, pt(i, ri, z), pt(i, ro, z), pt(i + 1, ro, z), pt(i + 1, ri, z))
    glEnd()
    glLineWidth(2.5); glColor4f(*color, 1)
    for r in (ri, ro * .88):
        for z in (-t - .01, t + .01):
            glBegin(GL_LINE_LOOP)
            for i in range(n):
                glVertex3f(*pt(i, r, z))
            glEnd()


def draw_bike(color):
    """Faces +X, about 2.4 cells long (before scaling), no rider."""
    wheel(-.75, color); wheel(.85, color)
    profile = [(-1.15, .95), (-.5, 1.12), (.15, .85), (.75, 1.18), (1.3, .8), (.6, .45), (-.55, .45)]
    t = .36
    for z in (-t, t):
        glBegin(GL_POLYGON); glColor4f(.07, .08, .11, 1)
        for x, y in profile:
            glVertex3f(x, y, z)
        glEnd()
        glLineWidth(2); glBegin(GL_LINE_LOOP); glColor4f(*color, 1)
        for x, y in profile:
            glVertex3f(x, y, z * 1.04)
        glEnd()
    glBegin(GL_QUADS)
    for a, b in zip(profile, profile[1:] + profile[:1]):
        quad((.1, .115, .15), 1, (*a, -t), (*b, -t), (*b, t), (*a, t))
    glEnd()
    box(-1.2, .72, -t, -1.12, .98, t, color)               # tail light
    glLineWidth(3); glColor4f(*color, 1); glBegin(GL_LINES)
    for x, y in (profile[0], profile[1], profile[3], profile[4]):
        glVertex3f(x, y, -t); glVertex3f(x, y, t)
    glEnd()


def load_bikes():
    """One display list per colour; falls back to the built-in mesh."""
    for name in MODEL_FILES:
        path = os.path.join(MODELS_DIR, name)
        if os.path.exists(path):
            try:
                model = mesh.Model(path, yaw=MODEL_YAW)
                return [model.compile(c) for c in COLORS]
            except (OSError, ValueError, IndexError) as err:
                print(f"Could not load {name}: {err}")
    lists = []
    for c in COLORS:
        lst = glGenLists(1)
        glNewList(lst, GL_COMPILE)
        glScalef(1.35, 1.35, 1.35); draw_bike(c)
        glEndList()
        lists.append(lst)
    return lists


# -- custom physics: rigid shards with gravity, bounce, friction --------------
class Shard:
    def __init__(self, pos, vel, color, size):
        self.p, self.v, self.color, self.s = list(pos), list(vel), color, size
        self.angle, self.spin = 0.0, random.uniform(-500, 500)
        self.axis = [random.uniform(-1, 1) for _ in range(3)]
        self.life = random.uniform(1.6, 3.0)

    def update(self, dt):
        self.life -= dt
        self.v[1] -= 25 * dt
        for i in range(3):
            self.p[i] += self.v[i] * dt
        half = self.s / 2
        for i, hi in ((0, GW), (2, GH)):             # bounce off arena walls
            if not half <= self.p[i] <= hi - half:
                self.p[i] = min(max(self.p[i], half), hi - half)
                self.v[i] *= -.5
        if self.p[1] < half:
            self.p[1] = half
            self.v = [self.v[0] * .75, -self.v[1] * .4, self.v[2] * .75]
            self.spin *= .7
        self.angle += self.spin * dt

    def draw(self):
        glPushMatrix(); glTranslatef(*self.p); glRotatef(self.angle, *self.axis)
        h = self.s / 2 * min(1, self.life)
        box(-h, -h, -h, h, h, h, tuple(c * .35 for c in self.color))
        edges(-h, -h, -h, h, h, h, self.color, 1)
        glPopMatrix()


def explode(shards, player, trail, color):
    x, z = player.pos
    x, z = min(max(x + .5, .5), GW - .5), min(max(z + .5, .5), GH - .5)
    dx, dz = player.direction.value
    for _ in range(45):
        shards.append(Shard((x, random.uniform(.2, 1.2), z),
                            (dx * 5 + random.uniform(-7, 7), random.uniform(2, 12), dz * 5 + random.uniform(-7, 7)),
                            color, random.uniform(.15, .45)))
    step = max(1, len(trail) // 120)                 # trail derezzes into cubes
    for cx, cz in trail[::step]:
        if 0 <= cx < GW and 0 <= cz < GH:
            shards.append(Shard((cx + .5, random.uniform(.3, 1.2), cz + .5),
                                (random.uniform(-2, 2), random.uniform(0, 5), random.uniform(-2, 2)),
                                color, .4))


# -- dynamic geometry -----------------------------------------------------------
def draw_trail(p, color, frac):
    n = len(p.trail_order)
    if n < 2:
        return
    ys = list(p.trail_ys[:n]) + [0.0] * (n - len(p.trail_ys))
    pts = [(x + .5, h, z + .5) for (x, z), h in zip(p.trail_order, ys)]
    (px, ph, pz), (hx, hh, hz) = pts[-2], pts[-1]
    pts[-1] = (px + (hx - px) * frac, ph + (hh - ph) * frac, pz + (hz - pz) * frac)
    glDepthMask(GL_FALSE)
    glBegin(GL_QUADS)
    for (ax, ay, az), (bx, by, bz) in zip(pts, pts[1:]):
        quad(color, .28, (ax, ay, az), (bx, by, bz), (bx, by + 1.3, bz), (ax, ay + 1.3, az))
    glEnd()
    glDepthMask(GL_TRUE)
    for off, width, alpha in ((1.3, 7, .2), (1.3, 2, 1), (.04, 2, .7)):
        glLineWidth(width); glColor4f(*color, alpha); glBegin(GL_LINE_STRIP)
        for x, h, z in pts:
            glVertex3f(x, h + off, z)
        glEnd()


def bike_pose(p, frac):
    """Head position interpolated between the previous and current cell."""
    x, z = p.pos
    dx, dz = p.direction.value
    back = (1 - frac) if p.alive_time > 0 else 0
    return x + .5 - dx * back, z + .5 - dz * back, math.degrees(math.atan2(dz, dx))


class Camera:
    def __init__(self):
        self.eye, self.target, self.heading = None, None, 0.0

    def apply(self, mode, cfg, player, frac, dt, aspect=W / H):
        yaw, pitch, dist = cfg
        if mode == "CHASE":
            x, z, head = bike_pose(player, frac)
            if self.eye is None:
                self.heading = head
            self.heading += ((head - self.heading + 180) % 360 - 180) * min(1, dt * 7 * turn_k())
            target, a = (x, 1.0 + .5 * player.y, z), math.radians(self.heading + 180 + yaw)
        else:
            target, a = (GW / 2, 0, GH / 2), math.radians(90 + yaw)
        el = math.radians(pitch)
        eye = (target[0] + math.cos(a) * math.cos(el) * dist,
               target[1] + math.sin(el) * dist,
               target[2] + math.sin(a) * math.cos(el) * dist)
        k = min(1, dt * 10 * turn_k())
        if self.eye is None:
            self.eye, self.target = eye, target
        self.eye = tuple(o + (n - o) * k for o, n in zip(self.eye, eye))
        self.target = tuple(o + (n - o) * k for o, n in zip(self.target, target))
        glMatrixMode(GL_PROJECTION); glLoadIdentity()
        gluPerspective(65 if mode == "CHASE" else 50, aspect, .3, 1500)
        glMatrixMode(GL_MODELVIEW); glLoadIdentity()
        gluLookAt(*self.eye, *self.target, 0, 1, 0)


# -- 2D overlay -----------------------------------------------------------------
def find_font():
    """A Tron-style font placed in Resource: tron.ttf or tron.otf."""
    for name in ("tron.ttf", "tron.otf", "Tron.ttf", "Tron.otf"):
        path = os.path.join(RESOURCE_DIR, name)
        if os.path.exists(path):
            return path
    return None


class Overlay:
    CELL = 11                                    # column width used to line text up

    def __init__(self):
        self.surf = pygame.Surface((W, H), pygame.SRCALPHA)
        self.font = gridfont.GridFont(11, 8, 13, 2)     # monospaced, so columns line up
        self.big = gridfont.GridFont(26, 19, 28, 4)
        self.custom = False
        path = find_font()
        if path:
            try:
                self.font, self.big = pygame.font.Font(path, 16), pygame.font.Font(path, 34)
                self.custom = True
            except (OSError, pygame.error) as err:
                print(f"Could not load {path}: {err}")
        self.tex = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, self.tex)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, W, H, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)

    def text(self, s, y, x=None, color=(220, 240, 250), big=False):
        font = self.big if big else self.font
        if not self.custom or x is None or big:
            img = font.render(s, True, color)
            self.surf.blit(img, (W // 2 - img.get_width() // 2 if x is None else x, y))
            return
        # proportional font: keep columns (separated by 2+ spaces) where they belong
        parts = list(re.finditer(r"\S+(?: \S+)*", s))
        for i, m in enumerate(parts):
            img = font.render(m.group(), True, color)
            if i + 1 < len(parts):
                room = (parts[i + 1].start() - m.start()) * self.CELL - 6
                if img.get_width() > room > 0:
                    img = pygame.transform.smoothscale(img, (room, img.get_height()))
            self.surf.blit(img, (x + m.start() * self.CELL, y))

    def flush(self):
        glDisable(GL_DEPTH_TEST); glEnable(GL_TEXTURE_2D)
        glMatrixMode(GL_PROJECTION); glLoadIdentity(); glOrtho(0, 1, 1, 0, -1, 1)
        glMatrixMode(GL_MODELVIEW); glLoadIdentity()
        glBindTexture(GL_TEXTURE_2D, self.tex)
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE,
                        pygame.image.tobytes(self.surf, "RGBA"))
        glColor4f(1, 1, 1, 1); glBegin(GL_QUADS)
        for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
            glTexCoord2f(u, v); glVertex2f(u, v)
        glEnd()
        glDisable(GL_TEXTURE_2D); glEnable(GL_DEPTH_TEST)


class Game:
    net, local = None, 0              # set by the LAN subclasses

    def __init__(self):
        pygame.mixer.pre_init(44100, -16, 2, 512)
        pygame.init()
        pygame.display.set_mode((W, H), pygame.OPENGL | pygame.DOUBLEBUF)
        pygame.display.set_caption("D-ARCADE Lightcycle 3D")
        glEnable(GL_DEPTH_TEST); glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glEnable(GL_LINE_SMOOTH)
        glClearColor(.004, .006, .012, 1)
        glFogi(GL_FOG_MODE, GL_LINEAR); glFogf(GL_FOG_START, 120); glFogf(GL_FOG_END, 480)
        glFogfv(GL_FOG_COLOR, (.03, .012, .02, 1))
        self.arena, self.overlay = None, Overlay()
        self.bikes = load_bikes()
        self.scenery = scenery.Scenery(MODELS_DIR)
        self.style = 0
        core.TICK_RATE = load_speed()
        TURN["level"] = load_turn()
        apply_turn()
        self.keys, self.cams, self.mode = load_settings()
        self.god, self.code, self.show_map = False, [], True
        MATCH.update(load_match())
        PROFILE["name"] = load_name()
        self.front = frontend.FrontEnd(self, sys.modules[__name__])
        self.screen = None if self.net else "main"       # LAN starts straight in the lobby
        self.lan = lanpage.LanPage(self, sys.modules[__name__])
        pygame.joystick.init()
        self.pads = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
        self.size = None
        self.scores = core.load_scores()
        self.menu, self.sel, self.waiting, self.notice = False, 0, False, ""
        self.running = True
        self.music = music.Music(RESOURCE_DIR)
        self.reset()

    def resize(self, count):
        global GW, GH
        size = modes.map_size(count)
        if size == self.size:
            return
        self.size = (GW, GH) = size
        core.GRID_W, core.GRID_H = size
        core.GRID_N = GW * GH
        core.NEIGHBORS = core._build_neighbor_table()
        if self.arena:
            glDeleteLists(self.arena, 1)
        self.arena = build_arena()

    def roster(self):
        """(mode name, humans, AI cycles) for the next round. PvP is humans only."""
        mode = modes.MODES[MATCH["mode"]]
        if mode == "NORMAL":
            return mode, 1, 3
        seats = 1 + len(modes.SEATS) + len(self.pads)
        if mode == "PVP":
            return mode, min(seats, max(2, MATCH["humans"])), 0
        humans = min(seats, MATCH["humans"])
        bots = min(MATCH["bots"], 10 - humans)
        return mode, humans, max(bots, 2 - humans)

    def reset(self):
        mode, humans, bots = self.roster()
        count = humans + bots
        self.resize(count)
        self.players = []
        for i, (pos, heading) in enumerate(modes.spawn(core, count)):
            cls = core.Player if i < humans else StyledAI
            color = tuple(int(c * 255) for c in COLORS[i])
            p = cls(f"P{i + 1}" if i < humans else f"ISO-{i + 1}", pos, heading, color, color, {})
            modes.equip(p)
            if i >= humans:
                p.style, p.target = self.style, None
            self.players.append(p)
        self.players[0].name = PROFILE["name"]
        for p in self.players[humans:]:
            p.target = self.players[0]
        self.humans, self.power = humans, mode == "POWER PLAY"
        self.cameras = [Camera() for _ in range(max(1, humans))]
        self.camera, self.shards = self.cameras[0], []
        self.acc, self.ticks, self.over, self.result = 0.0, 0, False, ""
        self.entry, self.name, self.score = False, "", 0
        self.cheated = False
        self.apply_god()

    def apply_god(self):
        p = self.players[0]
        p.god = self.god
        if self.god:
            p.cooldown = [0.0] * len(modes.ABILITIES)
            self.cheated = True

    def save(self):
        save_settings(self.keys, self.cams, self.mode)

    def konami(self, key):
        self.code = (self.code + [key])[-len(KONAMI):]
        if self.code != KONAMI:
            return False
        self.code, self.god = [], not self.god
        self.apply_god()
        return True

    def on_key(self, e):
        if self.screen and not self.menu:
            self.front.key(e)
            return
        k = e.key
        # settings key: " (F1 still works as a backup)
        menu_key = e.unicode == '"' or k in (pygame.K_QUOTEDBL, pygame.K_F1)
        if not (self.menu or self.entry or self.screen) and self.humans == 1 and self.konami(k):
            return                                       # swallow the final A
        if self.menu:
            if self.waiting:
                if k != pygame.K_ESCAPE:
                    if menu_key or k == pygame.K_RETURN:
                        self.notice = "That key is reserved"
                        return
                    action = ACTIONS[self.sel][0]
                    for other in self.keys:          # swap on conflict
                        if self.keys[other] == k:
                            self.keys[other] = self.keys[action]
                    self.keys[action] = k
                    save_settings(self.keys, self.cams, self.mode)
                self.waiting, self.notice = False, ""
            elif menu_key or k == pygame.K_ESCAPE:
                self.menu = False
            elif k in (pygame.K_UP, pygame.K_DOWN):
                self.sel = (self.sel + (1 if k == pygame.K_DOWN else -1)) % (len(ACTIONS) + 7)
            elif k == pygame.K_RETURN:
                n = len(ACTIONS)
                if n + 2 <= self.sel <= n + 4:           # match setup: new round
                    if self.sel == n + 2:
                        MATCH["mode"] = (MATCH["mode"] + 1) % len(modes.MODES)
                    elif self.sel == n + 3:
                        MATCH["humans"] = MATCH["humans"] % 10 + 1
                    else:
                        MATCH["bots"] = (MATCH["bots"] + 1) % (11 - MATCH["humans"])
                    MATCH["bots"] = min(MATCH["bots"], 10 - MATCH["humans"])
                    save_settings(self.keys, self.cams, self.mode)
                    self.reset()
                elif self.sel < len(ACTIONS):
                    self.waiting = True
                elif self.sel == len(ACTIONS):          # AI style: new round
                    self.style = (self.style + 1) % len(ai.STYLES)
                    self.reset()
                elif self.sel == len(ACTIONS) + 1:      # speed
                    core.TICK_RATE = SPEEDS[(SPEEDS.index(core.TICK_RATE) + 1) % len(SPEEDS)]
                    save_settings(self.keys, self.cams, self.mode)
                    self.reset()
                elif self.sel == len(ACTIONS) + 5:      # turn response, applies at once
                    TURN["level"] = (TURN["level"] + 1) % len(TURN_LEVELS)
                    apply_turn(self.players)
                    save_settings(self.keys, self.cams, self.mode)
                else:
                    self.keys = {a: pygame.key.key_code(n) for a, n in DEFAULT_KEYS.items()}
                    self.cams = {c: v[:] for c, v in DEFAULT_CAM.items()}
                    save_settings(self.keys, self.cams, self.mode)
            return
        if self.entry:
            if k == pygame.K_RETURN:
                self.scores, _ = core.update_scores(self.scores, self.name or "PLAYER", self.score)
                core.save_scores(self.scores)
                self.entry = False
            elif k == pygame.K_ESCAPE:
                self.entry = False
            elif k == pygame.K_BACKSPACE:
                self.name = self.name[:-1]
            elif e.unicode.isascii() and e.unicode.isalnum() and len(self.name) < core.MAX_NAME_LEN:
                self.name += e.unicode.upper()
            return
        if k == pygame.K_ESCAPE:
            if self.net:
                self.lan.open()
            else:
                self.front.open(not self.over)
        elif menu_key:
            self.menu = True
        elif k == self.keys["restart"] and self.over:
            self.reset()
        elif k == self.keys["music"]:
            self.music.toggle()
        elif k == self.keys["minimap"]:
            self.show_map = not self.show_map
        elif k == self.keys["cam_next"] and self.humans == 1:
            self.mode = (self.mode + 1) % len(CAMS)
        elif k == self.keys["cam_reset"] and self.humans == 1:
            self.cams[CAMS[self.mode]] = DEFAULT_CAM[CAMS[self.mode]][:]
        elif not self.over:
            self.player_key(k)

    def relative(self):
        """Chase views steer left/right; overhead views steer by map direction."""
        return CAMS[self.mode] == "CHASE" if self.humans == 1 else self.humans <= 4

    def steer(self, p, action):
        last = p.input_queue[-1] if p.input_queue else p.direction
        if self.relative():
            turn = {"left": core.turn_left, "right": core.turn_right}.get(action)
            if turn and len(p.input_queue) < core.INPUT_QUEUE_SIZE:
                p.input_queue.append(turn(last))
        else:
            d = D[action.upper()]
            if d != last and not d.is_opposite(last):
                p.input_queue.append(d)

    def player_key(self, k):
        names = ("up", "down", "left", "right")
        me = self.players[0]
        action = next((a for a in names if self.keys[a] == k), None)
        if action:
            self.steer(me, action)
        elif k == self.keys["jump"] and (self.power or self.god):
            modes.jump(core, me)
        elif (self.power or self.god) and pygame.K_1 <= k <= pygame.K_9:
            modes.use(core, me, k - pygame.K_1)
        for p, seat in zip(self.players[1:self.humans], modes.SEATS):
            if k in seat[:4]:
                self.steer(p, names[seat.index(k)])
            elif k in seat[4:]:
                self.seat_ability(p, ("next", "use", "jump")[seat.index(k) - 4])

    def seat_ability(self, p, what):
        if not self.power:
            return
        slots = modes.active_slots(p)
        if what == "jump":
            modes.jump(core, p)
        elif not slots:
            return
        elif what == "use":
            modes.use(core, p, p.selected if p.selected in slots else slots[0])
        else:
            i = slots.index(p.selected) if p.selected in slots else -1
            p.selected = slots[(i + 1) % len(slots)]

    def on_pad(self, e):
        if self.menu or self.screen or self.over:
            return
        index = next((i for i, j in enumerate(self.pads) if j.get_instance_id() == e.instance_id), None)
        seat = None if index is None else 1 + len(modes.SEATS) + index
        if seat is None or seat >= self.humans:
            return
        p = self.players[seat]
        if e.type == pygame.JOYHATMOTION and e.value != (0, 0):
            x, y = e.value
            self.steer(p, "left" if x < 0 else "right" if x > 0 else "up" if y > 0 else "down")
        elif e.type == pygame.JOYBUTTONDOWN and e.button in (0, 1, 4):
            self.seat_ability(p, {0: "use", 1: "jump", 4: "next"}[e.button])

    def update(self, dt):
        if self.screen and not self.net:
            return                              # paused behind the menus
        held = pygame.key.get_pressed()
        cfg = self.cams[CAMS[self.mode]]
        axis = lambda a, b: int(held[self.keys[a]]) - int(held[self.keys[b]])
        if not (self.menu or self.entry) and self.humans == 1:
            cfg[0] = (cfg[0] + axis("rot_right", "rot_left") * 90 * dt * turn_k()) % 360
            cfg[1] = min(89, max(8, cfg[1] + axis("pitch_up", "pitch_down") * 45 * dt * turn_k()))
            cfg[2] = min(300, max(5, cfg[2] + axis("zoom_out", "zoom_in") * 60 * dt))
        if self.menu and not self.net:
            return
        for s in self.shards:
            s.update(dt)
        self.shards = [s for s in self.shards if s.life > 0]
        if self.over:
            return
        self.acc += dt
        step = 1 / core.TICK_RATE
        while self.acc >= step and not self.over:
            self.acc -= step
            self.ticks += 1
            before = [(p, p.alive, list(p.trail_order)) for p in self.players]
            modes.tick(core, self.players)
            for i, (p, was, trail) in enumerate(before):
                if was and not p.alive:
                    explode(self.shards, p, trail, COLORS[i])
            self.over, self.result = core.evaluate_round(self.players)
            if self.over:
                self.score = self.players[0].points
                # only clean NORMAL rounds go on the leaderboard
                self.entry = not (self.cheated or MATCH["mode"])
                self.name = PROFILE["name"]

    def scene(self, camera, view, cfg, player, frac, dt, sky_dt, aspect):
        camera.apply(view, cfg, player, frac, dt, aspect)
        self.scenery.draw_sky(camera.eye, sky_dt)
        glEnable(GL_FOG)
        glCallList(self.arena)
        for p, bike, c in zip(self.players, self.bikes, COLORS):
            if p.alive:
                x, z, head = bike_pose(p, frac)
                lift = p.y_prev + (p.y - p.y_prev) * frac
                glPushMatrix(); glTranslatef(x, lift, z); glRotatef(-head, 0, 1, 0)
                glCallList(bike)
                if lift > .05:                       # ground marker under a jumping cycle
                    edges(-1.5, .03 - lift, -.5, 1.5, .03 - lift, .5, c, 2)
                if p.shield or p.god:
                    gold = (1.0, .85, .25) if p.god else c
                    edges(-2, .05, -.9, 2, 2.1, .9, gold, 1)
                glPopMatrix()
        for s in self.shards:
            s.draw()
        for p, c in zip(self.players, COLORS):       # translucent walls last
            if p.alive:
                draw_trail(p, c, frac)
        glDisable(GL_FOG)

    def draw(self, dt):
        glViewport(0, 0, W, H)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        if self.screen and not self.menu:                # main menu / info over the disk
            self.scenery.draw_menu_disk(W / H, pygame.time.get_ticks() / 1000)
            self.overlay.surf.fill((0, 0, 0, 0))
            self.front.draw(self.overlay)
            self.overlay.flush()
            return
        frac = 1 if self.over else min(1, self.acc * core.TICK_RATE)
        mode = CAMS[self.mode]
        step = 0 if self.menu else dt
        panes = []
        if 2 <= self.humans <= 4:                    # split screen
            rows = 1 if self.humans == 2 else 2
            pw, ph = W // 2, H // rows
            for i in range(self.humans):
                panes.append((i, pw * (i % 2), H - ph * (i // 2 + 1), pw, ph))
            for i, x, y, w, h in panes:
                p = self.players[i]
                glViewport(x, y, w, h)
                view = "CHASE" if p.alive else "TOP"
                cfg = DEFAULT_CAM["CHASE"] if p.alive else [0, 89, 150 * GW / 160]
                self.scene(self.cameras[i], view, cfg, p, frac, step, step if i == 0 else 0, w / h)
            glViewport(0, 0, W, H)
        else:
            me = self.players[self.local]
            if self.humans > 4:
                view, cfg = "TOP", [0, 89, 150 * GW / 160]
                mode = "TOP"
            else:
                view = "ORBIT" if mode == "CHASE" and not me.alive else mode
                cfg = self.cams[view][:]
                if view != "CHASE":
                    cfg[2] *= GW / 160
            self.scene(self.camera, view, cfg, me, frac, step, step, W / H)
        if self.menu:                                # separate scene behind the settings
            glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
            self.scenery.draw_menu_disk(W / H, pygame.time.get_ticks() / 1000)
        o = self.overlay
        o.surf.fill((0, 0, 0, 0))
        alive = sum(p.alive for p in self.players)
        if not self.menu:
            o.text(f'{modes.MODES[MATCH["mode"]]}   CAM {mode}   ALIVE {alive}/{len(self.players)}   " SETTINGS', 12, 16)
            for i, x, y, w, h in panes:
                p, top = self.players[i], H - y - h
                o.surf.fill((90, 170, 200, 160), (x, top, w, 1))
                o.surf.fill((90, 170, 200, 160), (x, top, 1, h))
                o.text(f"{p.name}  {p.points}" + ("" if p.alive else "  DEREZZED"), top + 40, x + 12, p.color)
                if self.power and i:
                    slots = modes.active_slots(p)
                    cur = p.selected if p.selected in slots else (slots[0] if slots else None)
                    label = "no ability yet" if cur is None else f"[{modes.ABILITIES[cur][0]}]" + (
                        f" {p.cooldown[cur]:.0f}s" if p.cooldown[cur] else " READY")
                    o.text(label, top + 66, x + 12, p.color)
            if (self.power or self.god) and not self.over:
                self.ability_bar(o)
        if self.show_map and not self.menu:
            self.minimap(o.surf, (150 if panes else 240) / GW, bool(panes))
        if self.god and not self.menu:
            o.text("GOD MODE", 66, 16, GOLD)
        if self.menu:
            o.text("SETTINGS", 36, 30, big=True)
            rows = [f"{label:<24}{'<press>' if self.waiting and i == self.sel else pygame.key.name(self.keys[a]).upper()}"
                    for i, (a, label) in enumerate(ACTIONS)]
            rows += [f"{'AI style':<24}{ai.STYLES[self.style]}",
                     f"{'Speed (moves/sec)':<24}{core.TICK_RATE}",
                     f"{'Game mode':<24}{modes.MODES[MATCH['mode']]}",
                     f"{'Humans (PvP/Power)':<24}{MATCH['humans']}",
                     f"{'AI cycles (Power Play)':<24}{MATCH['bots']}",
                     f"{'Turn response':<24}{TURN_LEVELS[TURN['level']][0]}", "Reset keys and camera"]
            for i, row in enumerate(rows):
                o.text(row, 88 + i * 24, 30, (255, 80, 60) if i == self.sel else (200, 235, 245))
            o.text(self.notice or "UP/DOWN select   ENTER change   ESC back", H - 60, 30)
        elif self.over:
            o.text(self.result, 150, big=True)
            o.text(f"SCORE {self.score}", 205)
            if self.entry:
                o.text(f"NAME: {self.name}_", 250, big=True)
                o.text("ENTER confirm   ESC skip", 300)
            else:
                if self.cheated:
                    o.text("GOD MODE ROUND - NOT RANKED", 235, color=GOLD)
                for i, (n, s) in enumerate(self.scores):
                    o.text(f"{i + 1:>2}. {n:<8} {s}", 270 + i * 26)
                o.text("Waiting for the host" if self.net and self.local else
                       f"Press {pygame.key.name(self.keys['restart']).upper()} to restart", H - 60)
        if self.net:
            self.net_overlay(o)
        o.flush()

    def ability_bar(self, o):
        p = self.players[self.local]
        n = modes.unlocked(p)
        key = pygame.key.name(self.keys["jump"]).upper()
        for i, (name, _) in enumerate(modes.ABILITIES):
            x, y = 16 + (i % 5) * 248, H - 62 + (i // 5) * 28
            locked = i >= n
            passive = name in modes.PASSIVE
            cooling = not locked and not passive and p.cooldown[i] > 0
            state = "--" if locked else "PASSIVE" if passive else f"{p.cooldown[i]:.0f}s" if cooling else ""
            color = (110, 120, 130) if locked or cooling else GOLD if p.god else (190, 245, 255)
            label = f"JUMP {key}" if name == "JUMP" else name
            o.surf.fill((0, 8, 16, 190), (x - 4, y - 2, 242, 24))
            o.text(f"{i + 1} {label[:12]:<12} {state}", y, x, color)
        if not p.god and n < len(modes.ABILITIES):
            o.text(f"{p.points} / {(n + 1) * modes.UNLOCK_EVERY} to next ability", H - 92, 16)

    def minimap(self, surf, k=1.5, centred=False):
        w, h = int(GW * k), int(GH * k)
        ox, oy = W - w - 16, 16          # upper right
        if centred:                       # split screen: sit on the divider
            ox, oy = (W - w) // 2, 4 if self.humans == 2 else (H - h) // 2
        pygame.draw.rect(surf, (0, 8, 16, 190), (ox, oy, w, h))
        pygame.draw.rect(surf, (110, 200, 230, 255), (ox - 1, oy - 1, w + 2, h + 2), 1)
        pt = lambda c: (ox + int((c[0] + .5) * k), oy + int((c[1] + .5) * k))
        for i, (p, col) in enumerate(zip(self.players, COLORS)):
            if not p.alive:
                continue
            rgb = tuple(int(c * 255) for c in col)
            if len(p.trail_order) > 1:
                pygame.draw.lines(surf, rgb, False, [pt(c) for c in p.trail_order], 2)
            mine = i == self.local if self.net else i < self.humans
            pygame.draw.circle(surf, GOLD if mine and p.god else rgb, pt(p.pos), 4)
            if mine:
                pygame.draw.circle(surf, (255, 255, 255), pt(p.pos), 6, 1)

    def save_before_exit(self):
        pass                                  # LAN clients restore their own settings

    def row_at(self, pos):
        """Index of the main-menu or settings row under the mouse, else None."""
        x, y = pos
        if self.menu:
            top, step, count, right = 88, 24, len(ACTIONS) + 7, 490
        elif self.screen == "main":
            top, step, count, right = 190, 42, len(self.front.rows()), 460
        else:
            return None
        i = (y - top + 5) // step
        return i if 20 <= x <= right and 0 <= i < count else None

    def press_key(self, key):
        self.on_key(pygame.event.Event(pygame.KEYDOWN, key=key, unicode=""))

    def on_hover(self, pos):
        i = self.row_at(pos)
        if self.menu:
            if i is not None and not self.waiting:
                self.sel = i
        elif self.screen == "main":
            if i is not None and not self.front.editing:
                self.front.sel = i
        elif self.screen == "lan" and not self.lan.tutorial:
            for n in range(len(lanpage.BUTTONS)):
                if self.lan.button_rect(n).collidepoint(pos):
                    self.lan.button = n

    def on_click(self, pos, button=1):
        """Mouse works beside the keys. Right click steps a value backwards."""
        i = self.row_at(pos)
        if self.menu:
            if self.waiting:                             # a click cancels rebinding
                self.waiting, self.notice = False, ""
            elif i is not None:
                self.sel = i
                self.press_key(pygame.K_RETURN)
            elif pos[1] >= H - 70:                       # the "back" line
                self.press_key(pygame.K_ESCAPE)
        elif self.screen == "main":
            if self.front.editing:
                self.press_key(pygame.K_RETURN)
            elif i is not None:
                self.front.sel = i
                self.front.choose(self.front.rows()[i][0], -1 if button == 3 else 1, True)
        elif self.screen == "info":
            self.screen = "main"
        elif self.screen == "lan" and button == 1:
            self.lan.click(pos)

    def run(self):
        clock = pygame.time.Clock()
        while self.running:
            dt = min(clock.tick(60) / 1000, .1)
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    self.running = False
                elif e.type == pygame.KEYDOWN:
                    self.on_key(e)
                elif e.type == pygame.MOUSEBUTTONDOWN and e.button in (1, 3):
                    self.on_click(e.pos, e.button)
                elif e.type == pygame.MOUSEMOTION:
                    self.on_hover(e.pos)
                elif e.type in (pygame.JOYHATMOTION, pygame.JOYBUTTONDOWN):
                    self.on_pad(e)
            if self.screen == "lan":
                self.lan.poll()
            self.update(dt)
            self.draw(dt)
            pygame.display.flip()
        self.save_before_exit()
        save_settings(self.keys, self.cams, self.mode)
        pygame.quit()


def main():
    import argparse
    parser = argparse.ArgumentParser(description="D-ARCADE Lightcycle 3D")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--host", action="store_true", help="host a LAN match")
    group.add_argument("--join", metavar="IP", help="join a LAN match")
    parser.add_argument("--port", type=int, default=50777)
    args = parser.parse_args()
    if not (args.host or args.join):
        Game().run()
        return
    import net
    classes = net.make(sys.modules[__name__])
    try:
        game = classes[0](args.port) if args.host else classes[1](args.join, args.port)
    except OSError as err:
        sys.exit(f"Network error: {err}")
    game.run()


if __name__ == "__main__":
    main()

"""Game modes, spawning, Power Play abilities and the tick that supports them."""
import math
import pygame

MODES = ["NORMAL", "PVP", "POWER PLAY"]
UNLOCK_EVERY = 500           # points per new ability
KILL_POINTS = 500
# name, cooldown in seconds; list order = unlock order = keys 1-9
ABILITIES = [("BOOST", 8), ("JUMP", 4), ("DOUBLE JUMP", 0), ("AIR TURN", 0), ("ALL BOOST", 12),
             ("ALL JUMP", 20), ("SHIELD", 20), ("BRAKE", 8), ("PURGE TRAIL", 30)]
PASSIVE = ("DOUBLE JUMP", "AIR TURN")            # switch on when unlocked, no key of their own
IDX = {name: i for i, (name, _) in enumerate(ABILITIES)}
BOOST_SECONDS = SHIELD_SECONDS = 5
ALL_BOOST_SECONDS, ALL_JUMP_SECONDS, BRAKE_SECONDS = 5, 6, 3

# Jump physics, in world units (one grid cell = 1, walls are WALL_HEIGHT tall).
# A cycle only crashes into a wall while it is lower than the wall.
JUMP_HEIGHT, JUMP_TIME, WALL_HEIGHT, BIKE_HEIGHT, MAX_JUMPS = 2.0, 0.4, 1.3, 0.8, 2

# keyboard seats 2-4: up, down, left, right, next ability, use ability, jump
SEATS = [(pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT, pygame.K_RSHIFT, pygame.K_RCTRL, pygame.K_RETURN),
         (pygame.K_t, pygame.K_g, pygame.K_f, pygame.K_h, pygame.K_v, pygame.K_b, pygame.K_y),
         (pygame.K_KP8, pygame.K_KP5, pygame.K_KP4, pygame.K_KP6, pygame.K_KP7, pygame.K_KP9, pygame.K_KP0)]


def map_size(count):
    """160x120 for up to 4 cycles, then the area grows with the player count."""
    k = math.sqrt(max(count, 4) / 4)
    return int(round(160 * k / 4)) * 4, int(round(120 * k / 4)) * 4


def spawn(core, count, margin=6):
    """Up to 4: the original corner pinwheel. More: two facing rows, staggered
    so nobody starts head-on. Everyone gets a long clear run."""
    D = core.Direction
    left, right = margin, core.GRID_W - 1 - margin
    top, bottom = margin, core.GRID_H - 1 - margin
    if count <= 4:
        corners = [((left, top), D.RIGHT), ((right, top), D.DOWN),
                   ((right, bottom), D.LEFT), ((left, bottom), D.UP)]
        return [corners[0], corners[2]] if count == 2 else corners[:count]
    gap = (right - left) / ((count + 1) // 2)
    return [((int(left + gap * (i // 2 + .25 + .5 * (i % 2))), bottom if i % 2 else top),
             D.UP if i % 2 else D.DOWN) for i in range(count)]


def equip(p):
    p.points, p.kills, p.alive_time, p.selected = 0, 0, 0.0, 0
    p.boost = p.shield = p.brake = p.all_jump = p.jumps = 0
    p.y = p.vy = p.y_prev = 0.0                   # height above the floor and vertical speed
    p.trail_ys = [0.0] * len(p.trail_order)       # the wall follows the cycle: height of every trail cell
    p.trail_h = {c: 0.0 for c in p.trail}
    p.god = False
    p.cooldown = [0.0] * len(ABILITIES)


def unlocked(p):
    return len(ABILITIES) if p.god else min(len(ABILITIES), p.points // UNLOCK_EVERY)


def has(p, name):
    return IDX[name] < unlocked(p)


def airborne(p):
    return p.y > 0 or p.vy > 0


def can_air_turn(p):
    return has(p, "AIR TURN") or p.all_jump > 0


def active_slots(p):
    """Unlocked abilities that are triggered by a key (not passive, not jump)."""
    return [i for i, (name, _) in enumerate(ABILITIES)
            if i < unlocked(p) and name not in PASSIVE and name != "JUMP"]


def jump(core, p):
    """Start a jump, or add a second one mid-air if DOUBLE JUMP is unlocked.
    Returns True if the cycle left the ground / got a new impulse."""
    if not p.alive or not has(p, "JUMP"):
        return False
    v0 = 4 * JUMP_HEIGHT / JUMP_TIME
    free = p.god or p.all_jump > 0
    if not airborne(p):
        slot = IDX["JUMP"]
        if p.cooldown[slot] > 0 and not free:
            return False
        p.cooldown[slot] = 0 if free else ABILITIES[slot][1]
        p.vy, p.jumps = v0, 1
        return True
    if p.jumps < MAX_JUMPS and (free or has(p, "DOUBLE JUMP")):   # never more than 2 jumps
        p.vy, p.jumps = v0, p.jumps + 1
        return True
    return False


def use(core, p, i):
    """Trigger ability i (0-8) from its number key. Returns True if it fired."""
    if not p.alive or i >= unlocked(p):
        return False
    name, cooldown = ABILITIES[i]
    if name == "JUMP":
        return jump(core, p)
    if name in PASSIVE or (p.cooldown[i] > 0 and not p.god):
        return False
    rate = core.TICK_RATE
    if name == "BOOST":
        p.boost = int(rate * BOOST_SECONDS)
    elif name == "ALL BOOST":
        p.boost = int(rate * ALL_BOOST_SECONDS)
    elif name == "ALL JUMP":
        p.all_jump = int(rate * ALL_JUMP_SECONDS)
    elif name == "SHIELD":
        p.shield = int(rate * SHIELD_SECONDS)
    elif name == "BRAKE":
        p.brake = int(rate * BRAKE_SECONDS)
    elif name == "PURGE TRAIL":
        p.trail.clear(); p.trail_order.clear()
        p.trail.add(p.pos); p.trail_order.append(p.pos)
        p.trail_ys, p.trail_h = [p.y], {p.pos: p.y}
    p.cooldown[i] = 0 if p.god else cooldown
    return True


def _fly(core, p):
    """One physics step: constant gravity, so the arc is a true parabola."""
    if not airborne(p):
        return
    dt = 1 / core.TICK_RATE
    g = 8 * JUMP_HEIGHT / JUMP_TIME ** 2
    p.y += p.vy * dt - .5 * g * dt * dt
    p.vy -= g * dt
    if p.y <= 0:
        p.y = p.vy = 0.0
        p.jumps = 0


def _move(core, players, movers):
    for p in movers:
        if p.god:                                     # turn away from the arena edge
            inside = lambda d: 0 <= p.pos[0] + d.value[0] < core.GRID_W and 0 <= p.pos[1] + d.value[1] < core.GRID_H
            want = p.input_queue[0] if p.input_queue else p.pending_direction
            if not inside(want):
                p.input_queue.clear()
                p.pending_direction = next(d for d in (p.direction, core.turn_right(p.direction),
                                                       core.turn_left(p.direction)) if inside(d))
        if airborne(p) and not can_air_turn(p):       # no steering mid-jump without AIR TURN
            p.input_queue.clear(); p.pending_direction = p.direction
        p.step()                                      # the trail stays unbroken, even in the air
        _fly(core, p)
        p.own_h = p.trail_h.get(p.pos) if p.hit_own_trail else None
        p.trail_ys.append(p.y)                        # the wall is laid at the cycle's height
        p.trail_h[p.pos] = p.y
    for p in movers:
        x, y = p.pos
        if not (0 <= x < core.GRID_W and 0 <= y < core.GRID_H):
            p.alive = False
            continue
        if p.shield or p.god:
            continue
        # a wall is solid from where it was laid up to WALL_HEIGHT above it; fly over or under it
        hit = lambda h: h is not None and h - BIKE_HEIGHT < p.y < h + WALL_HEIGHT
        owner = next((q for q in players if q is not p and p.pos in q.trail and hit(q.trail_h.get(p.pos))), None)
        if hit(p.own_h) or owner:
            p.alive = False
            if owner:
                owner.kills += 1


def tick(core, players):
    """One tick. Boosted cycles move twice, braking cycles every other tick."""
    dt = 1 / core.TICK_RATE
    for p in players:
        p.y_prev = p.y
    for sub in (0, 1):
        movers = [p for p in players if p.alive and
                  (p.boost if sub else not (p.brake and p.brake % 2))]
        if not movers:
            continue
        ais = [p for p in movers if isinstance(p, core.AIPlayer)]
        if ais:
            grid = core.build_occupancy_grid(players)
            for a in ais:
                a.decide([q for q in players if q is not a and q.alive], grid)
        _move(core, players, movers)
        for p in players:                             # after all checks, like the original
            if not p.alive:
                p.derez()
    for p in players:
        for name in ("boost", "shield", "brake", "all_jump"):
            setattr(p, name, max(0, getattr(p, name) - 1))
        p.cooldown = [max(0.0, c - dt) for c in p.cooldown]
        if p.alive:
            p.alive_time += dt
        p.points = int(p.alive_time) * core.SCORE_MULTIPLIER + p.kills * KILL_POINTS

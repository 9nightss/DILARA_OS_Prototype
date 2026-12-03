"""Game modes, spawning, Power Play abilities and the tick that supports them."""
import math
import pygame

MODES = ["NORMAL", "PVP", "POWER PLAY"]
UNLOCK_EVERY = 1500          # points per new ability
KILL_POINTS = 500
# name, cooldown in seconds; list order = unlock order = keys 1-9
ABILITIES = [("BOOST", 8), ("JUMP", 4), ("DOUBLE JUMP", 7), ("AIR TURN", 10), ("ALL BOOST", 12),
             ("ALL JUMP", 20), ("SHIELD", 20), ("BRAKE", 8), ("PURGE TRAIL", 30)]
JUMP_CELLS, DOUBLE_CELLS = 4, 8

# keyboard seats 2-4: up, down, left, right, next ability, use ability
SEATS = [(pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT, pygame.K_RSHIFT, pygame.K_RCTRL),
         (pygame.K_t, pygame.K_g, pygame.K_f, pygame.K_h, pygame.K_v, pygame.K_b),
         (pygame.K_KP8, pygame.K_KP5, pygame.K_KP4, pygame.K_KP6, pygame.K_KP7, pygame.K_KP9)]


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
    p.air = p.boost = p.shield = p.brake = p.all_jump = 0
    p.air_turn, p.god = False, False
    p.cooldown = [0.0] * len(ABILITIES)


def unlocked(p):
    return len(ABILITIES) if p.god else min(len(ABILITIES), p.points // UNLOCK_EVERY)


def use(core, p, i):
    """Trigger ability i (0-8). Returns True if it fired."""
    if not p.alive or i >= unlocked(p) or (p.cooldown[i] > 0 and not p.god):
        return False
    name, cooldown = ABILITIES[i]
    rate = core.TICK_RATE
    if name in ("JUMP", "DOUBLE JUMP"):
        if p.air and not p.all_jump:
            return False
        cells = DOUBLE_CELLS if name == "DOUBLE JUMP" or p.all_jump else JUMP_CELLS
        p.air, p.air_turn = cells + 1, bool(p.all_jump)
    elif name == "AIR TURN":
        if not p.air or p.air_turn:
            return False
        p.air_turn = True
    elif name == "BOOST":
        p.boost = int(rate * 1.5)
    elif name == "ALL BOOST":
        p.boost = int(rate * 5)
    elif name == "ALL JUMP":
        p.all_jump = int(rate * 6)
    elif name == "SHIELD":
        p.shield = int(rate * 2)
    elif name == "BRAKE":
        p.brake = int(rate * 3)
    elif name == "PURGE TRAIL":
        p.trail.clear(); p.trail_order.clear()
        p.trail.add(p.pos); p.trail_order.append(p.pos)
    p.cooldown[i] = 0 if p.god else cooldown
    return True


def _move(core, players, movers):
    for p in movers:
        if p.god:                                     # turn away from the arena edge
            inside = lambda d: 0 <= p.pos[0] + d.value[0] < core.GRID_W and 0 <= p.pos[1] + d.value[1] < core.GRID_H
            want = p.input_queue[0] if p.input_queue else p.pending_direction
            if not inside(want):
                p.input_queue.clear()
                p.pending_direction = next(d for d in (p.direction, core.turn_right(p.direction),
                                                       core.turn_left(p.direction)) if inside(d))
        if p.air and not p.air_turn:                  # no steering mid-jump
            p.input_queue.clear(); p.pending_direction = p.direction
        was_solid_before = len(p.trail)
        p.step()
        if p.air:
            p.air -= 1
            if p.air:                                 # still airborne: leave no wall
                p.trail_order.pop()
                if len(p.trail) > was_solid_before:
                    p.trail.discard(p.pos)
            else:
                p.air_turn = False
    for p in movers:
        x, y = p.pos
        if not (0 <= x < core.GRID_W and 0 <= y < core.GRID_H):
            p.alive = False
            continue
        if p.air or p.shield or p.god:
            continue
        owner = next((q for q in players if q is not p and p.pos in q.trail), None)
        if p.hit_own_trail or owner:
            p.alive = False
            if owner:
                owner.kills += 1


def tick(core, players):
    """One tick. Boosted cycles move twice, braking cycles every other tick."""
    dt = 1 / core.TICK_RATE
    for sub in (0, 1):
        movers = [p for p in players if p.alive and
                  (p.boost if sub else not (p.brake and p.brake % 2))]
        if not movers:
            continue
        ais = [p for p in movers if isinstance(p, core.AIPlayer) and not p.air]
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


def segments(cells):
    """Split a trail where jumps left gaps."""
    out = []
    for c in cells:
        if out and abs(c[0] - out[-1][-1][0]) + abs(c[1] - out[-1][-1][1]) == 1:
            out[-1].append(c)
        else:
            out.append([c])
    return out

"""Enemy styles. Both look only at nearby cells, so they stay fast on a big map."""
import random

STYLES = ["ARCADE 1982", "HUNTER"]


def make_ai(core):
    def free(grid, x, y):
        return 0 <= x < core.GRID_W and 0 <= y < core.GRID_H and grid[y * core.GRID_W + x] == core.OPEN

    def run_length(grid, pos, d, limit):
        x, y = pos
        for n in range(limit):
            x, y = x + d.value[0], y + d.value[1]
            if not free(grid, x, y):
                return n
        return limit

    def room(grid, start, limit):
        """Flood fill that stops after `limit` cells."""
        seen = [start[1] * core.GRID_W + start[0]]
        found = set(seen)
        for cur in seen:
            for n in core.NEIGHBORS[cur]:
                if n not in found and grid[n] == core.OPEN:
                    found.add(n); seen.append(n)
                    if len(seen) >= limit:
                        return limit
        return len(seen)

    class StyledAI(core.AIPlayer):
        style = 0
        target = None                      # the human cycle

        def decide(self, opponents, grid):
            d = self.direction
            options = []
            for nd in (d, core.turn_left(d), core.turn_right(d)):
                x, y = self.pos[0] + nd.value[0], self.pos[1] + nd.value[1]
                if free(grid, x, y):
                    options.append((nd, (x, y)))
            if not options:
                self.pending_direction = d
                return
            pick = self.arcade if self.style == 0 else self.hunter
            self.pending_direction = pick(options, grid)

        def toward(self, pos, lead):
            t = self.target
            gx = t.pos[0] + t.direction.value[0] * lead
            gy = t.pos[1] + t.direction.value[1] * lead
            return abs(pos[0] - gx) + abs(pos[1] - gy)

        def arcade(self, options, grid):
            """Modelled on descriptions of the 1982 enemies: long straight runs,
            late turns, occasional lunges, and no idea how much space is left."""
            ahead = next((o for o in options if o[0] == self.direction), None)
            sides = [o for o in options if o[0] != self.direction]
            if ahead and (not sides or run_length(grid, self.pos, self.direction, 4) >= 3):
                roll = random.random()
                if roll > .07:
                    return self.direction
                if roll < .04 and self.target and self.target.alive:   # lunge to cut off
                    return min(options, key=lambda o: self.toward(o[1], 10))[0]
            pool = sides or options
            return max(pool, key=lambda o: run_length(grid, self.pos, o[0], 25) + random.random() * 8)[0]

        def hunter(self, options, grid):
            """Aims ahead of the player, but refuses pockets that are too small."""
            sizes = [(o, room(grid, o[1], 400)) for o in options]
            best = max(s for _, s in sizes)
            safe = [o for o, s in sizes if s >= best * .8]
            if not (self.target and self.target.alive):
                return max(safe, key=lambda o: run_length(grid, self.pos, o[0], 30))[0]
            return min(safe, key=lambda o: self.toward(o[1], 12) + random.random() * 3)[0]

    return StyledAI

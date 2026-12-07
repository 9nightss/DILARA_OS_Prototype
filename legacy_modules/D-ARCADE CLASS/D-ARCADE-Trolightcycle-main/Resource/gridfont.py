"""Built-in squared, wide-tracked display font in the Tron spirit, drawn from
line segments. A tron.ttf / tron.otf placed in Resource replaces it."""
import pygame

# strokes on a grid 4 wide and 6 tall; points are "xy", strokes separated by spaces
G = {
    "A": "06,01,10,30,41,46 03,43", "B": "00,06,36,45,44,33,03 00,30,41,42,33", "C": "40,10,01,05,16,46",
    "D": "00,06,36,45,41,30,00", "E": "40,00,06,46 03,33", "F": "40,00,06 03,33",
    "G": "40,10,01,05,16,46,43,23", "H": "00,06 40,46 03,43", "I": "10,30 20,26 16,36",
    "J": "40,45,36,16,05", "K": "00,06 40,13,03 13,46", "L": "00,06,46", "M": "06,00,23,40,46",
    "N": "06,00,46,40", "O": "10,30,41,45,36,16,05,01,10", "P": "06,00,30,41,42,33,03",
    "Q": "10,30,41,45,36,16,05,01,10 24,46", "R": "06,00,30,41,42,33,03 23,46",
    "S": "40,10,01,02,13,33,44,45,36,06", "T": "00,40 20,26", "U": "00,05,16,36,45,40",
    "V": "00,04,26,44,40", "W": "00,06,23,46,40", "X": "00,01,45,46 40,41,05,06",
    "Y": "00,02,13,33,42,40 23,26", "Z": "00,40,41,05,06,46",
    "0": "10,30,41,45,36,16,05,01,10 14,32", "1": "11,20,26 16,36", "2": "00,30,41,42,33,13,04,06,46",
    "3": "00,30,41,42,33,13 33,44,45,36,06", "4": "00,03,43 40,46", "5": "40,00,03,33,44,45,36,06",
    "6": "40,10,01,05,16,36,45,44,33,03", "7": "00,40,41,23,26",
    "8": "10,30,41,42,33,13,02,01,10 13,04,05,16,36,45,44,33", "9": "43,13,02,01,10,30,41,45,36,06",
    "-": "13,33", "_": "06,46", "+": "13,33 22,24", "=": "12,32 14,34", "/": "05,41", ":": "22,22 24,24",
    ".": "26,26", ",": "25,16", ";": "22,22 25,16", "'": "20,21", '"': "10,11 30,31", "!": "20,24 26,26",
    "?": "01,10,30,41,42,23,24 26,26", "(": "30,21,25,36", ")": "10,21,25,16", "[": "30,10,16,36",
    "]": "10,30,36,16", "<": "31,13,35", ">": "11,33,15", "|": "20,26", "*": "11,35 31,15 13,33",
    "#": "10,16 30,36 02,42 04,44", "%": "05,41 00,01 45,46", "&": "46,11,20,31,04,05,16,26,44",
}


class GridFont:
    def __init__(self, advance, width, height, stroke):
        self.advance, self.w, self.h, self.stroke = advance, width, height, stroke
        self.cache = {}

    def _glyph(self, ch, color):
        key = (ch, color)
        if key not in self.cache:
            k = 4                                             # supersample for smooth edges
            pad, s = self.stroke, self.stroke * k
            img = pygame.Surface(((self.w + 2 * pad) * k, (self.h + 2 * pad) * k), pygame.SRCALPHA)
            img.fill((*color, 0))
            for stroke in G.get(ch, G["?"]).split():
                pts = [(pad * k + int(p[0]) * self.w * k / 4, pad * k + int(p[1]) * self.h * k / 6)
                       for p in stroke.split(",")]
                for a, b in zip(pts, pts[1:]):
                    pygame.draw.line(img, color, a, b, s)
                for p in pts:
                    pygame.draw.circle(img, color, p, s / 2)
            self.cache[key] = pygame.transform.smoothscale(
                img, (self.w + 2 * pad, self.h + 2 * pad))
        return self.cache[key]

    def render(self, text, antialias, color):
        color = tuple(color[:3])
        out = pygame.Surface((max(1, len(text) * self.advance + 2 * self.stroke),
                              self.h + 4 * self.stroke), pygame.SRCALPHA)
        for i, ch in enumerate(text.upper()):
            if ch != " ":
                out.blit(self._glyph(ch, color), (i * self.advance, 0))
        return out

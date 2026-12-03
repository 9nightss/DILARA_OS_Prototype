"""Background music.

# TODO: temporary placeholder. For the finished production, put your own track
# next to this file and set MUSIC_FILE to its name; the synth loop is then unused.
"""
import array, math, os
import pygame

MUSIC_FILE = "music.ogg"    # TODO: replace with the final soundtrack (ogg / mp3 / wav)
VOLUME = 0.35


def _placeholder_loop(rate, channels):
    """TODO: remove with the final soundtrack. A generated 4-bar synth pulse."""
    step = int(rate * 60 / 110 / 4)                 # sixteenth note at 110 BPM
    roots = [45, 45, 41, 43]                        # A, A, F, G
    pattern = [0, 12, 7, 12, 0, 12, 10, 7] * 2
    out = array.array("h")
    for root in roots:
        for i, offset in enumerate(pattern):
            arp = 440 * 2 ** ((root + offset + 12 - 69) / 12)
            bass = 440 * 2 ** ((root - 12 - 69) / 12)
            for n in range(step):
                t = n / rate
                env = min(1, n / 200) * (1 - n / step)           # no clicks
                v = (2 * ((t * arp) % 1) - 1) * .16 * env
                bt = (i % 4 * step + n) / rate                   # bass restarts each beat
                v += math.sin(math.tau * bass * bt) * .35 * math.exp(-bt * 5) * min(1, bt * 300)
                if i % 4 == 0:                                   # kick
                    v += math.sin(math.tau * (45 * t + 6 * (1 - math.exp(-t * 30)))) * .4 * (1 - n / step)
                out.extend([int(max(-1, min(1, v)) * 30000)] * channels)
    return out.tobytes()


class Music:
    def __init__(self, folder):
        self.on, self.sound, self.file = True, None, False
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            path = os.path.join(folder, MUSIC_FILE)
            if os.path.exists(path):
                pygame.mixer.music.load(path)
                pygame.mixer.music.set_volume(VOLUME)
                pygame.mixer.music.play(-1)
                self.file = True
            else:
                rate, fmt, channels = pygame.mixer.get_init()
                if fmt != -16:
                    raise pygame.error("mixer is not 16-bit")
                self.sound = pygame.mixer.Sound(buffer=_placeholder_loop(rate, channels))
                self.sound.set_volume(VOLUME)
                self.sound.play(-1)
        except pygame.error as err:
            print(f"Music disabled: {err}")

    def toggle(self):
        self.on = not self.on
        if self.file:
            (pygame.mixer.music.unpause if self.on else pygame.mixer.music.pause)()
        elif self.sound:
            if self.on:
                self.sound.play(-1)
            else:
                self.sound.stop()

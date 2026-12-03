"""Sky set pieces (Recognizers, solar sailer) and the menu disk."""
import math, os
from OpenGL.GL import *
import mesh


class Scenery:
    def __init__(self, folder):
        self.t = 0.0
        self.recognizer = self._load(folder, "recognizer.stl", 17, (1.0, .1, .06))
        self.disk = self._load(folder, "disk.stl", 8, (.8, .96, 1.0))
        self.sailer = self._load(folder, "sailer.stl", 55, (1.0, .82, .5))

    @staticmethod
    def _load(folder, name, length, color):
        try:
            return mesh.Model(os.path.join(folder, name), length=length).compile(color)
        except (OSError, ValueError, IndexError, ZeroDivisionError) as err:
            print(f"Scenery skipped, {name}: {err}")
            return None

    @staticmethod
    def _orbit(lst, eye, azimuth, elevation, dist):
        x, z = math.cos(azimuth) * dist, math.sin(azimuth) * dist
        glPushMatrix()
        glTranslatef(eye[0] + x, eye[1] + math.tan(math.radians(elevation)) * dist, eye[2] + z)
        glRotatef(math.degrees(math.atan2(-math.cos(azimuth), -math.sin(azimuth))), 0, 1, 0)
        glCallList(lst); glPopMatrix()

    def draw_sky(self, eye, dt):
        """Call right after the camera is set and before the arena. Objects keep a
        fixed distance from the camera, and everything drawn later covers them."""
        self.t += dt
        t = self.t
        glDisable(GL_DEPTH_TEST); glDisable(GL_FOG)
        if self.recognizer:
            for i in range(4):
                self._orbit(self.recognizer, eye, i * math.tau / 4 + t * .035,
                            2.0 + (i % 2) * 1.5 + math.sin(t * .6 + i * 2) * .6, 150 + (i % 2) * 40)
        if self.sailer:
            a = -math.pi / 2 + t * .05
            glLineWidth(1.5); glColor4f(1, .85, .55, .45); glBegin(GL_LINE_LOOP)
            y = eye[1] + math.tan(math.radians(5)) * 220 + 6
            for i in range(120):
                b = i / 120 * math.tau
                glVertex3f(eye[0] + math.cos(b) * 220, y, eye[2] + math.sin(b) * 220)
            glEnd()
            self._orbit(self.sailer, eye, a, 5, 220)
        glEnable(GL_DEPTH_TEST)

    def draw_menu_disk(self, aspect, seconds):
        """Identity disk held in the middle of the screen, rotating."""
        if not self.disk:
            return
        glMatrixMode(GL_PROJECTION); glLoadIdentity()
        h = 7.0
        glOrtho(-h * aspect, h * aspect, -h, h, -50, 50)
        glMatrixMode(GL_MODELVIEW); glLoadIdentity()
        glRotatef(12, 1, 0, 0); glRotatef(seconds * 45, 0, 1, 0)
        glTranslatef(0, -4, 0)           # model rests on y=0 and is 8 units tall
        glCallList(self.disk)

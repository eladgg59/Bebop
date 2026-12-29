"""Bebop's own ball while the file ball is off: glowing threads wound round a ball that never keeps still."""
import math
import random

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QRadialGradient

THREADS, BRIGHT, STEPS = 58, 15, 76    # the first BRIGHT ones are thicker and stronger
LOBES = 6    # bumps around the edge


def unit(v):
    d = math.sqrt(sum(a * a for a in v)) or 1
    return [a / d for a in v]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


class Quick:
    """The same lines worked out by numpy, about ten times sooner. Qt's lines are made once and look right at numpy's memory,
    so for a new picture only the numbers change."""

    def __init__(self, threads):
        import numpy as np
        import shiboken6
        a = np.array(threads)    # thread, point, what is known of it
        self.xyz, self.own = [a[..., i] for i in range(3)], a[..., 3]
        self.swells = [(a[..., i], a[..., i + 1]) for i in (4, 6, 8)]
        count = STEPS * len(threads), STEPS // 2 * BRIGHT
        self.memory = [np.zeros((n, 4)) for n in count]    # must live as long as the lines
        if self.memory[0].itemsize != 8 or not all(m.flags["C_CONTIGUOUS"] for m in self.memory):
            raise ValueError
        every, self.rough = ([shiboken6.wrapInstance(m.ctypes.data + 32 * i, QLineF) for i in range(len(m))] for m in self.memory)
        self.bright, self.thin = every[:STEPS * BRIGHT], every[STEPS * BRIGHT:]
        self.memory[0][1] = 1, 2, 3, 4
        if (every[1].x1(), every[1].y1(), every[1].x2(), every[1].y2()) != (1, 2, 3, 4):    # a Qt that keeps its lines differently
            raise ValueError

    def lines(self, R, X, Y, Z, waves, lobe, mid):
        q = self.xyz[0] * X + self.xyz[1] * Y + self.xyz[2] * Z
        q6 = (q * q * q) ** 2    # to the sixth power it is strong at the edge and nothing in the middle
        far = self.own + (q6 * lobe).real
        for (a, b), (s, c) in zip(self.swells, waves):
            far = far + a * c + b * s
        q = mid + q * (R * far)
        for m, some, step in ((self.memory[0], q, 1), (self.memory[1], q[:BRIGHT], 2)):
            for i, part in enumerate((some[:, :-step:step], some[:, step::step])):
                m[:, 2 * i], m[:, 2 * i + 1] = part.real.ravel(), part.imag.ravel()
        return self.thin, self.bright, self.rough


class Energy:
    def __init__(self, seed=4):
        rnd = random.Random(seed)
        some = lambda: unit([rnd.gauss(0, 1) for _ in range(3)])
        # Slow swells that travel over the ball. sin(a + time) is split into sin a and cos a here,
        # so a picture needs no sines for each point, only a few multiplications.
        swells = [([q * f for q in some()], size) for f, size in ((2.4, .05), (3.6, .04), (5.2, .026))]
        self.threads = []
        for _ in range(THREADS):
            n = some()
            u = unit(cross(n, [.3, .5, .8]))
            v = cross(n, u)
            off = rnd.uniform(-.42, .42)
            wide = math.sqrt(1 - off * off)
            frays = [(k, rnd.uniform(0, .034) / math.sqrt(k / 4), rnd.uniform(0, math.tau)) for k in (4, 7, 11)]
            points = []
            for i in range(STEPS + 1):
                a = i / STEPS * math.tau
                x, y, z = (wide * (math.cos(a) * u[j] + math.sin(a) * v[j]) + off * n[j] for j in range(3))
                own = 1 + sum(size * math.sin(k * a + start) for k, size, start in frays)
                turns = [(x * w[0] + y * w[1] + z * w[2], size) for w, size in swells]
                points.append((x, y, z, own, *(size * f(q) for q, size in turns for f in (math.sin, math.cos))))
            self.threads.append(points)
        self.glow, self.still = None, False    # the light behind the threads as a picture, and is it that picture now
        try:
            self.quick = Quick(self.threads)
        except (ImportError, AttributeError, RuntimeError, TypeError, ValueError):    # without numpy it takes longer and looks the same
            self.quick = None

    @staticmethod
    def swing(cx, cy, t, level):
        """What is the same for every point of one picture."""
        ca, sa, tilt = math.cos(t * .55), math.sin(t * .55), .34
        # the screen is one complex number for each point: right is real, down is imaginary
        X, Y, Z = complex(ca, sa * tilt), complex(0, .94), complex(sa, -ca * tilt)
        grow = 1 + 1.1 * level
        waves = [(math.sin(q) * grow, math.cos(q) * grow) for q in (t * 1.7, 2 - t * 2.3, 4 + t * 3.1)]
        size = .042 + .03 * level * (1 + math.sin(t * 5)) / 2
        return X, Y, Z, waves, size * complex(math.cos(t * .8), math.sin(t * .8)), complex(cx, cy)

    def shapes(self, cx, cy, R, t, level):
        """Where every thread is now, as points (right, down). t is his own clock, level is how lively he is (0 to 1)."""
        X, Y, Z, ((s1, c1), (s2, c2), (s3, c3)), lobe, mid = self.swing(cx, cy, t, level)
        out = []
        for points in self.threads:
            line = []
            for x, y, z, own, a1, b1, a2, b2, a3, b3 in points:
                q = x * X + y * Y + z * Z
                q3 = q * q * q    # to the sixth power it is strong at the edge and nothing in the middle
                q = mid + q * (R * (own + a1 * c1 + b1 * s1 + a2 * c2 + b2 * s2 + a3 * c3 + b3 * s3 + (q3 * q3 * lobe).real))
                line.append((q.real, q.imag))
            out.append(line)
        return out

    def lines(self, cx, cy, R, t, level):
        """The thin threads, the bright ones, and the bright ones in longer pieces, which is enough for the blurry part."""
        all_ = self.shapes(cx, cy, R, t, level)
        cut = lambda some, step=1: [QLineF(*a, *b) for line in some for a, b in zip(line[::step], line[step::step])]
        return cut(all_[BRIGHT:]), cut(all_[:BRIGHT]), cut(all_[:BRIGHT], 2)

    def draw(self, p, w, h, t, level, col):
        cx, cy, R = w / 2, h * .47, min(w, h) * .355
        col = QColor(col)

        def tint(alpha, light=100):
            c = col.lighter(light)
            c.setAlpha(max(0, min(255, int(alpha))))
            return c
        p.save()
        def light(p, x, y):
            g = QRadialGradient(QPointF(x, y), R * 1.75)
            for at, a in ((0, 78), (.42, 58), (.6, 40), (.8, 12), (1, 0)):
                g.setColorAt(at, tint(a * (1 + .5 * level)))
            p.setPen(Qt.NoPen); p.setBrush(g)
            p.drawEllipse(QPointF(x, y), R * 1.75, R * 1.75)
        # The light only changes when he starts or stops talking or thinking. The rest of the time it's a picture that is ready.
        ratio = p.device().devicePixelRatioF()
        key = w, h, level, col.rgba(), ratio
        self.still = bool(self.glow and self.glow[0] == key)
        if self.still and not self.glow[1]:
            pic = QPixmap(round(w * ratio), round(h * ratio))
            pic.setDevicePixelRatio(ratio)
            pic.fill(Qt.transparent)
            q = QPainter(pic)
            light(q, cx, cy)
            q.end()
            self.glow = key, pic
        elif not self.still:
            self.glow = key, None
        p.drawPixmap(0, 0, self.glow[1]) if self.still else light(p, cx, cy)
        p.setBrush(Qt.NoBrush)
        # Short straight lines with flat ends look the same as one long bent line here, and Qt draws them several times quicker.
        thin_ones, bright, rough = self.quick.lines(R, *self.swing(cx, cy, t, level)) if self.quick else self.lines(cx, cy, R, t, level)
        p.setCompositionMode(QPainter.CompositionMode_Plus)    # where threads cross, their light adds up
        thin = max(.8, R / 190)
        p.setPen(QPen(tint(62 + 30 * level), thin, Qt.SolidLine, Qt.FlatCap))
        p.drawLines(thin_ones)
        for wide, alpha, light in ((7, 17, 100), (3.4, 38, 100), (1.35, 150, 125)):    # a wide faint one under a sharp one is the glow
            p.setPen(QPen(tint(alpha * (1 + .4 * level), light), thin * wide, Qt.SolidLine, Qt.FlatCap))
            p.drawLines(bright if wide < 6 else rough)
        p.restore()

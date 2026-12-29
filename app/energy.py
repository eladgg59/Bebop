"""Bebop's own ball while the file ball is off: glowing threads wound round a ball that never keeps still."""
import math
import random

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient

THREADS, BRIGHT, STEPS = 58, 15, 76    # the first BRIGHT ones are thicker and stronger
LOBES = 6    # bumps around the edge


def unit(v):
    d = math.sqrt(sum(a * a for a in v)) or 1
    return [a / d for a in v]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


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

    def shapes(self, cx, cy, R, t, level):
        """Where every thread is now, as points (right, down). t is his own clock, level is how lively he is (0 to 1)."""
        ca, sa, tilt = math.cos(t * .55), math.sin(t * .55), .34
        # the screen is one complex number for each point: right is real, down is imaginary
        X, Y, Z = complex(ca, sa * tilt), complex(0, .94), complex(sa, -ca * tilt)
        grow = 1 + 1.1 * level
        (s1, c1), (s2, c2), (s3, c3) = ((math.sin(q) * grow, math.cos(q) * grow) for q in (t * 1.7, 2 - t * 2.3, 4 + t * 3.1))
        size = .042 + .03 * level * (1 + math.sin(t * 5)) / 2
        lobe = size * complex(math.cos(t * .8), math.sin(t * .8))
        mid, out = complex(cx, cy), []
        for points in self.threads:
            line = []
            for x, y, z, own, a1, b1, a2, b2, a3, b3 in points:
                q = x * X + y * Y + z * Z
                q3 = q * q * q    # to the sixth power it is strong at the edge and nothing in the middle
                q = mid + q * (R * (own + a1 * c1 + b1 * s1 + a2 * c2 + b2 * s2 + a3 * c3 + b3 * s3 + (q3 * q3 * lobe).real))
                line.append((q.real, q.imag))
            out.append(line)
        return out

    def draw(self, p, w, h, t, level, col):
        cx, cy, R = w / 2, h * .47, min(w, h) * .355
        col = QColor(col)

        def tint(alpha, light=100):
            c = col.lighter(light)
            c.setAlpha(max(0, min(255, int(alpha))))
            return c
        p.save()
        p.setPen(Qt.NoPen)
        g = QRadialGradient(QPointF(cx, cy), R * 1.75)
        for at, a in ((0, 78), (.42, 58), (.6, 40), (.8, 12), (1, 0)):
            g.setColorAt(at, tint(a * (1 + .5 * level)))
        p.setBrush(g)
        p.drawRect(QRectF(0, 0, w, h))
        p.setBrush(Qt.NoBrush)
        lines = self.shapes(cx, cy, R, t, level)
        # Short straight lines with flat ends look the same as one long bent line here, and Qt draws them several times quicker.
        cut = lambda some, step=1: [QLineF(*a, *b) for line in some for a, b in zip(line[::step], line[step::step])]
        thin_ones, bright, rough = cut(lines[BRIGHT:]), cut(lines[:BRIGHT]), cut(lines[:BRIGHT], 2)    # rough is enough for the blurry part
        p.setCompositionMode(QPainter.CompositionMode_Plus)    # where threads cross, their light adds up
        thin = max(.8, R / 190)
        p.setPen(QPen(tint(62 + 30 * level), thin, Qt.SolidLine, Qt.FlatCap))
        p.drawLines(thin_ones)
        for wide, alpha, light in ((7, 17, 100), (3.4, 38, 100), (1.35, 150, 125)):    # a wide faint one under a sharp one is the glow
            p.setPen(QPen(tint(alpha * (1 + .4 * level), light), thin * wide, Qt.SolidLine, Qt.FlatCap))
            p.drawLines(bright if wide < 6 else rough)
        p.restore()

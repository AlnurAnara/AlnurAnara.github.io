"""Turning a hand-drawn path (camera pixels) into turtle waypoints.

    raw fingertip points ──EMA smoothing + min spacing──▶ strokes (px)
        ──fit to canvas (uniform scale, flip y)──▶ strokes (turtlesim units)
        ──Ramer-Douglas-Peucker──▶ few waypoints per stroke
"""

import math

# turtlesim's window is 11.09 x 11.09 units; keep the drawing well inside
CANVAS_MIN = 1.5
CANVAS_MAX = 9.5


class StrokeRecorder:
    """Collects strokes while the pen (pinch) is down."""

    def __init__(self, alpha=0.5, min_spacing_px=3.0, min_stroke_px=15.0,
                 max_points=3000):
        self.alpha = alpha                  # EMA weight of the newest sample
        self.min_spacing = min_spacing_px
        self.min_stroke = min_stroke_px     # shorter strokes = accidental pinch
        self.max_points = max_points
        self.strokes = []                   # finished strokes
        self.current = None                 # stroke being drawn
        self._ema = None
        self._last_raw = None

    @property
    def drawing(self):
        return self.current is not None

    def add(self, p):
        if self.current is None:
            self.current, self._ema = [], None
        self._last_raw = p
        if self._ema is None:
            self._ema = p
        else:
            a = self.alpha
            self._ema = (a * p[0] + (1 - a) * self._ema[0],
                         a * p[1] + (1 - a) * self._ema[1])
        if (not self.current or _d(self._ema, self.current[-1]) >= self.min_spacing) \
                and self.total_points() < self.max_points:
            self.current.append(self._ema)

    def end_stroke(self):
        # The moving average lags behind the finger, so without this the end
        # of every stroke would be cut short (stars would not close).
        if self.current and self._last_raw is not None \
                and _d(self._last_raw, self.current[-1]) >= self.min_spacing:
            self.current.append(self._last_raw)
        if self.current is not None and path_length(self.current) >= self.min_stroke:
            self.strokes.append(self.current)
        self.current, self._ema, self._last_raw = None, None, None

    def all_strokes(self):
        return self.strokes + ([self.current] if self.current else [])

    def total_points(self):
        return sum(len(s) for s in self.all_strokes())

    def clear(self):
        self.strokes, self.current, self._ema, self._last_raw = [], None, None, None


def _d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def path_length(pts):
    return sum(_d(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def fit_to_canvas(strokes_px, lo=CANVAS_MIN, hi=CANVAS_MAX):
    """Scale + translate pixel strokes into turtlesim coordinates.

    Uniform scale keeps the shape's proportions; the drawing is centred in
    the [lo, hi] square. Image y grows downward, turtlesim y upward, so y is
    flipped. Returns (strokes_world, scale_units_per_px).
    """
    pts = [p for s in strokes_px for p in s]
    if not pts:
        return [], 0.0
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    size = hi - lo
    s = size / max(w, h, 1e-6)
    cx_px, cy_px = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    c = (lo + hi) / 2
    world = [[(c + s * (x - cx_px), c - s * (y - cy_px)) for x, y in st]
             for st in strokes_px]
    return world, s


def _point_segment_dist(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return _d(p, a)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    return _d(p, (ax + t * dx, ay + t * dy))


def rdp(pts, eps):
    """Ramer-Douglas-Peucker polyline simplification (iterative)."""
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        best, idx = 0.0, None
        for k in range(i + 1, j):
            dd = _point_segment_dist(pts[k], pts[i], pts[j])
            if dd > best:
                best, idx = dd, k
        if idx is not None and best > eps:
            keep[idx] = True
            stack.extend([(i, idx), (idx, j)])
    return [p for p, k in zip(pts, keep) if k]


WORLD_SIZE = 11.088            # turtlesim window, units
SAFE_MIN, SAFE_MAX = 0.7, 10.4  # keep the drawing away from the walls


def camera_to_world(strokes_px, frame_w, frame_h, lo=SAFE_MIN, hi=SAFE_MAX):
    """Map the camera picture 1:1 onto the turtlesim window.

    The whole camera frame is scaled to fit the turtlesim window, so a small
    drawing stays small and a drawing in the top-left corner of the camera
    image is drawn in the top-left corner of turtlesim. If part of the drawing
    would come too close to a wall, it is shifted inside the safe area (and
    shrunk only if it is bigger than the safe area).
    Returns (strokes_world, scale_units_per_px).
    """
    s = WORLD_SIZE / max(frame_w, frame_h)
    off_x = (WORLD_SIZE - s * frame_w) / 2
    off_y = (WORLD_SIZE - s * frame_h) / 2
    world = [[(off_x + s * x, off_y + s * (frame_h - y)) for x, y in st]
             for st in strokes_px]
    pts = [p for st in world for p in st]
    if not pts:
        return [], s
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    size = hi - lo
    k = min(1.0, size / max(x1 - x0, y1 - y0, 1e-9))       # shrink only if too big
    if k < 1.0:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        world = [[(cx + k * (x - cx), cy + k * (y - cy)) for x, y in st] for st in world]
        x0, x1 = cx + k * (x0 - cx), cx + k * (x1 - cx)
        y0, y1 = cy + k * (y0 - cy), cy + k * (y1 - cy)
        s *= k
    dx = (lo - x0) if x0 < lo else (hi - x1) if x1 > hi else 0.0
    dy = (lo - y0) if y0 < lo else (hi - y1) if y1 > hi else 0.0
    world = [[(x + dx, y + dy) for x, y in st] for st in world]
    return world, s


def prepare(strokes_px, eps=0.08, frame_size=None):
    """Full pipeline: pixel strokes -> simplified turtlesim waypoint strokes.

    frame_size=(w, h): keep the drawing's real size and position (camera
    picture = turtlesim window). frame_size=None: stretch the drawing to fill
    the canvas.
    """
    if frame_size is not None:
        world, _ = camera_to_world(strokes_px, *frame_size)
    else:
        world, _ = fit_to_canvas(strokes_px)
    return [rdp(s, eps) for s in world if len(s) >= 2]


def distance_to_polyline(p, poly):
    if len(poly) == 1:
        return _d(p, poly[0])
    return min(_point_segment_dist(p, poly[i], poly[i + 1]) for i in range(len(poly) - 1))

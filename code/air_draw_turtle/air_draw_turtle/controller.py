"""Executes a drawing plan on the turtle (pure Python, no ROS).

For every stroke:
    1. pen UP
    2. TRAVEL to the stroke start: the Q-learning agent drives while far
       away, a P-controller does the precise final approach
    3. pen DOWN (stroke colour)
    4. DRAW: P-controller visits every waypoint in order
Finally the pen is lifted.

`step(x, y, theta)` is called at a fixed rate with the current pose and
returns a Command. Pen changes are requested through Command.pen and the
executor waits until the caller confirms them with ack_pen(), because
turtlesim's /set_pen is a service call that completes asynchronously.
"""

import math
from dataclasses import dataclass

PEN_COLORS = [(255, 255, 255), (255, 214, 0), (255, 105, 97), (120, 255, 150),
              (90, 220, 255), (255, 140, 255)]
PEN_WIDTH = 4


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


@dataclass
class Command:
    linear: float = 0.0
    angular: float = 0.0
    pen: tuple = None          # (on: bool, (r, g, b)) when a pen change is requested
    done: bool = False
    status: str = ''


def go_to(x, y, theta, tx, ty, tol=0.05, v_max=2.0, w_max=4.0,
          k_lin=4.0, k_ang=6.0, turn_in_place=math.radians(20), v_floor=0.3):
    """P-controller toward (tx, ty). Returns (linear, angular, reached).

    The turtle only drives forward when the heading error is small; larger
    errors are corrected by turning on the spot. With the pen down that
    keeps corners sharp, because turtlesim draws nothing while rotating.
    """
    dx, dy = tx - x, ty - y
    d = math.hypot(dx, dy)
    if d < tol:
        return 0.0, 0.0, True
    err = wrap(math.atan2(dy, dx) - theta)
    ang = max(-w_max, min(w_max, k_ang * err))
    speed = min(v_max, max(v_floor, k_lin * d))   # large v_floor = pass through without braking
    lin = 0.0 if abs(err) > turn_in_place else speed * math.cos(err)
    return lin, ang, False


def corner_angle(a, b, c):
    """Turning angle at b when going a -> b -> c (0 = straight on)."""
    h1 = math.atan2(b[1] - a[1], b[0] - a[0])
    h2 = math.atan2(c[1] - b[1], c[0] - b[0])
    return abs(wrap(h2 - h1))


class PlanExecutor:
    def __init__(self, strokes, autopilot=None, q_handoff=1.0, q_max_steps=300,
                 q_stall_steps=60, colors=PEN_COLORS):
        """strokes: list of waypoint lists in turtlesim units."""
        self.autopilot = autopilot
        self.q_handoff = q_handoff          # switch Q -> P controller inside this radius
        self.q_max_steps = q_max_steps      # give up on Q and use P after this many steps
        self.q_stall_steps = q_stall_steps  # ...or after this many steps without progress
        self.steps = []
        for i, st in enumerate(strokes):
            if len(st) < 2:
                continue
            self.steps.append(('pen', False, None))
            self.steps.append(('travel', st[0]))
            self.steps.append(('pen', True, colors[i % len(colors)]))
            self.steps.append(('draw', list(st[1:])))
        if self.steps:
            self.steps.append(('pen', False, None))
        self.n_strokes = sum(1 for s in self.steps if s[0] == 'draw')
        self.i = 0
        self.wp = 0
        self.pen_pending = False
        self.pen_requested = False
        self.travel_q_steps = 0
        self.q_given_up = False
        self.best_d, self.best_at = float('inf'), 0
        self.stats = {'q_steps': 0, 'p_steps': 0, 'q_fallbacks': 0, 'q_travels': 0}
        if autopilot is not None:
            autopilot.reset()

    @property
    def done(self):
        return self.i >= len(self.steps)

    def stroke_index(self):
        return sum(1 for s in self.steps[:self.i] if s[0] == 'draw')

    def ack_pen(self):
        if self.pen_pending:
            self.pen_pending = False
            self.pen_requested = False
            self._advance()

    def _advance(self):
        self.i += 1
        self.wp = 0
        self.travel_q_steps = 0
        self.q_given_up = False
        self.best_d, self.best_at = float('inf'), 0
        if self.autopilot is not None:
            self.autopilot.reset()

    def step(self, x, y, theta):
        if self.done:
            return Command(done=True, status='finished')
        kind = self.steps[self.i][0]
        stroke = f'stroke {min(self.stroke_index() + 1, self.n_strokes)}/{self.n_strokes}'

        if kind == 'pen':
            _, on, color = self.steps[self.i]
            if not self.pen_requested:
                self.pen_requested = True
                self.pen_pending = True
                return Command(pen=(on, color), status=f'{stroke}: pen {"down" if on else "up"}')
            return Command(status=f'{stroke}: waiting for pen')

        if kind == 'travel':
            target = self.steps[self.i][1]
            d = math.hypot(target[0] - x, target[1] - y)
            if self.autopilot is not None and not self.q_given_up and d > self.q_handoff:
                if self.travel_q_steps == 0:
                    self.stats['q_travels'] += 1
                if d < self.best_d - 0.1:
                    self.best_d, self.best_at = d, self.travel_q_steps
                stalled = self.travel_q_steps - self.best_at > self.q_stall_steps
                if stalled or self.travel_q_steps >= self.q_max_steps:
                    self.q_given_up = True
                    self.stats['q_fallbacks'] += 1
                else:
                    lin, ang, _a, guarded = self.autopilot.command(x, y, theta, goal=target)
                    self.travel_q_steps += 1
                    self.stats['q_steps'] += 1
                    return Command(lin, ang, status=f'{stroke}: travel (Q-agent)'
                                   + (' recovering' if guarded else ''))
            lin, ang, reached = go_to(x, y, theta, *target, tol=0.05)
            self.stats['p_steps'] += 1
            if reached:
                self._advance()
                return self.step(x, y, theta)
            return Command(lin, ang, status=f'{stroke}: travel (fine approach)')

        # draw
        wps = self.steps[self.i][1]
        while self.wp < len(wps):
            target = wps[self.wp]
            prev = wps[self.wp - 1] if self.wp > 0 else self._stroke_start()
            # Pass smoothly through gentle bends; stop exactly at sharp corners
            # (and at the end of the stroke), where the turtle turns on the spot.
            smooth = (self.wp + 1 < len(wps)
                      and corner_angle(prev, target, wps[self.wp + 1]) < math.radians(25))
            lin, ang, reached = go_to(x, y, theta, *target,
                                      tol=0.12 if smooth else 0.05,
                                      v_floor=1.4 if smooth else 0.3)
            if not reached:
                self.stats['p_steps'] += 1
                return Command(lin, ang, status=f'{stroke}: drawing {self.wp + 1}/{len(wps)}')
            self.wp += 1
        self._advance()
        return self.step(x, y, theta)

    def _stroke_start(self):
        # the 'travel' step two places before this 'draw' step holds the start point
        return self.steps[self.i - 2][1]

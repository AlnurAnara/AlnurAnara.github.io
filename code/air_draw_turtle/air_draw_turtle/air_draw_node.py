#!/usr/bin/env python3
"""Air Draw: draw in the air with your finger; one turtle per line redraws it.

    1 finger (index) up      DRAW a line (red dot on the fingertip)
    fold the finger          the line ends; point again elsewhere = new line
    open palm, hold 1 s      every line gets its own turtle and they all draw
                             at the same time, where you drew them; afterwards
                             each turtle keeps moving along its line until the
                             next drawing starts
    2 fingers                while turtles draw: STOP
                             while you draw (hold 1 s): stop, clear, NEW drawing

turtle1 draws the first line. For every further line a new turtle is spawned
in the centre of the window. Each turtle drives to the start of its line
with the pen up - the trained Q-learning agent from the turtlesim_ql project
does this driving (a P-controller does the last metre) - then puts the pen
down and draws its line with a P-controller. Then it lifts the pen and keeps
patrolling its line: back and forth for an open line, round and round for a
closed shape.

Keys in the camera window: d = draw now, u = undo line, c = clear,
                           r = turtle1 to centre, q = quit
"""

import copy
import os
import time

import cv2
import numpy as np
import rclpy
from geometry_msgs.msg import PoseStamped, Twist
from nav_msgs.msg import Path
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import String
from std_srvs.srv import Empty
from turtlesim.msg import Pose
from turtlesim.srv import Kill, SetPen, Spawn, TeleportAbsolute

import math

from air_draw_turtle.controller import (PEN_COLORS, PEN_WIDTH, PlanExecutor,
                                       corner_angle, go_to)
from air_draw_turtle.drawing import StrokeRecorder, prepare
from air_draw_turtle.hand_gestures import (HoldDetector, PointPen,
                                           count_fingers, fingers_up)
from air_draw_turtle.q_autopilot import QAutopilot
from air_draw_turtle.vision import (DEFAULT_MODEL, HAND_CONNECTIONS,
                                    HandDetector, image_msg_to_bgr)

CENTRE = 5.544          # where turtlesim puts turtle1, and where new turtles appear
MAX_TURTLES = 8


def bgr(rgb):
    return (rgb[2], rgb[1], rgb[0])


def is_two_fingers(lm):
    up = fingers_up(lm)
    return up['index'] and up['middle'] and not (up['ring'] or up['pinky'])


class Patrol:
    """Keep moving along a drawn line after it has been drawn.

    Open line: back and forth (end -> start -> end ...).
    Closed shape (start close to end): round and round in the same direction.
    """

    def __init__(self, pts):
        self.pts = [tuple(p) for p in pts]
        self.closed = len(self.pts) >= 3 and math.dist(self.pts[0], self.pts[-1]) < 0.4
        self.forward = False            # the turtle starts at the end of its line
        self.route = []
        self.prev = self.pts[-1]

    def _refill(self):
        if self.closed:
            self.route = self.pts[1:]
        else:
            seq = self.pts if self.forward else self.pts[::-1]
            self.route = seq[1:]
            self.forward = not self.forward

    def step(self, x, y, theta):
        for _ in range(len(self.pts) + 2):
            if not self.route:
                self._refill()
            target = self.route[0]
            nxt = self.route[1] if len(self.route) > 1 else None
            smooth = nxt is not None and corner_angle(self.prev, target, nxt) < math.radians(25)
            lin, ang, reached = go_to(x, y, theta, *target,
                                      tol=0.12 if smooth else 0.05,
                                      v_floor=1.4 if smooth else 0.3)
            if not reached:
                return lin, ang
            self.prev = self.route.pop(0)
        return 0.0, 0.0


class TurtleWorker:
    """One turtle that draws one line, then patrols it."""

    def __init__(self, name, plan, color, points):
        self.name = name
        self.plan = plan
        self.color = color
        self.points = points        # the line, turtlesim units
        self.phase = 'draw'         # draw -> patrol, or stopped
        self.patrol = None
        self.ready = False          # spawned and connected
        self.cmd_pub = None
        self.pen_cli = None
        self.pending_pen = None     # (on, colour) waiting to be sent to /set_pen
        self.pen_in_flight = False
        self.status = 'spawning'


class AirDrawNode(Node):
    def __init__(self):
        super().__init__('air_draw_node')
        p = self.declare_parameter
        p('image_topic', '/camera/image_raw')
        p('model_path', DEFAULT_MODEL)
        p('qtable_path', '')
        p('use_q_transit', True)
        p('hold_frames', 15)            # ~1 s at 15 fps for palm / 2-finger commands
        p('control_rate', 20.0)
        p('simplify_eps', 0.08)         # RDP tolerance in turtlesim units
        p('size_mode', 'camera')        # 'camera' = same size/place as drawn, 'fit' = fill window
        p('show_window', True)
        g = lambda n: self.get_parameter(n).value  # noqa: E731

        self.eps = float(g('simplify_eps'))
        self.show_window = bool(g('show_window'))
        self.use_q = bool(g('use_q_transit'))
        self.size_mode = str(g('size_mode'))
        self.frame_size = None

        # ── ROS interfaces (turtle1 + global turtlesim services) ─────
        self.cmd_pub = self.create_publisher(Twist, '/turtle1/cmd_vel', 10)
        self.status_pub = self.create_publisher(String, '/air_draw/status', 10)
        self.path_pub = self.create_publisher(Path, '/air_draw/path', 1)
        self.create_subscription(Image, g('image_topic'), self.image_cb,
                                 qos_profile_sensor_data)
        self.create_subscription(Pose, '/turtle1/pose', self.pose_cb, 10)
        self.pen_cli = self.create_client(SetPen, '/turtle1/set_pen')
        self.clear_cli = self.create_client(Empty, '/clear')
        self.spawn_cli = self.create_client(Spawn, '/spawn')
        self.kill_cli = self.create_client(Kill, '/kill')
        self.teleport_cli = self.create_client(TeleportAbsolute, '/turtle1/teleport_absolute')

        # ── Perception & drawing state ───────────────────────────
        self.detector = HandDetector(g('model_path'), self.get_logger())
        self.point = PointPen()
        self.recorder = StrokeRecorder()
        hold = int(g('hold_frames'))
        self.palm_hold = HoldDetector(hold)
        self.two_hold = HoldDetector(hold)              # new drawing (while drawing)
        self.stop_hold = HoldDetector(max(3, hold // 3))  # stop (while turtles draw)

        self.autopilot = None
        qpath = self._find_qtable(g('qtable_path'))
        if self.use_q and qpath:
            try:
                self.autopilot = QAutopilot(qpath)
                self.get_logger().info(f'🧠 Q-table loaded for pen-up travel: {qpath}')
            except Exception as e:  # noqa: BLE001
                self.get_logger().error(f'Q-table not usable ({e}); using P-controller only')
        elif self.use_q:
            self.get_logger().warn('No Q-table found; pen-up travel uses the P-controller')

        self.mode = 'DRAW'            # DRAW (you draw) or PLAYBACK (turtles draw)
        self.workers = []
        self.poses = {}               # turtle name -> latest Pose
        self.extra = {}               # spawned turtle name -> (pub, sub, client)
        self.spawn_count = 0
        self.cleaned_up = False       # leftover turtles from earlier runs removed?
        self.pose = None
        self.status = 'ready - point 1 finger to draw'
        self.pen_down = False
        self.cursor = None
        self.fps = 0.0
        self._t_frame = None
        self._t_play = 0.0

        self.create_timer(1.0 / float(g('control_rate')), self.control_loop)
        self.get_logger().info(
            '✍️  Air Draw ready: 1 finger = draw, fold finger = end line, '
            'open palm 1 s = turtles draw, 2 fingers = stop / new drawing')

    def _find_qtable(self, param_path):
        cands = [param_path] if param_path else []
        try:
            from ament_index_python.packages import get_package_share_directory
            cands.append(os.path.join(get_package_share_directory('air_draw_turtle'),
                                      'models', 'q_table.npy'))
        except Exception:  # noqa: BLE001
            pass
        cands.append(os.path.expanduser('~/ros2_rl_ws/src/turtlesim_ql/q_table.npy'))
        for c in cands:
            if c and os.path.exists(os.path.expanduser(c)):
                return os.path.expanduser(c)
        return None

    # ── Callbacks ────────────────────────────────────────────────
    def pose_cb(self, msg):
        self.pose = msg
        self.poses['turtle1'] = msg

    def image_cb(self, msg):
        now = time.monotonic()
        if self._t_frame is not None and now > self._t_frame:
            self.fps = 0.9 * self.fps + 0.1 / (now - self._t_frame)
        self._t_frame = now

        try:
            frame = image_msg_to_bgr(msg)
        except ValueError as e:
            self.get_logger().error(str(e), throttle_duration_sec=5.0)
            return
        frame = cv2.flip(frame, 1)                      # mirror view
        self.frame_size = (frame.shape[1], frame.shape[0])
        lm = self.detector.detect(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

        if self.mode == 'DRAW':
            self.handle_draw_mode(lm)
        else:
            stop = lm is not None and (is_two_fingers(lm) or count_fingers(lm) == 0)
            if self.stop_hold.update(stop):
                self.stop_turtles()

        if self.show_window:
            self.draw_overlay(frame, lm)

    def handle_draw_mode(self, lm):
        if lm is None:
            self.recorder.end_stroke()
            self.point.reset()
            self.pen_down, self.cursor = False, None
            self.palm_hold.reset()
            self.two_hold.reset()
            return

        self.pen_down = self.point.update(lm)
        self.cursor = lm[8]                             # index fingertip
        if self.pen_down:
            # short grace period after the pose changes: the pen stays down,
            # but the fingertip of a non-pointing hand is not recorded
            if self.point.pointing_now:
                self.recorder.add(self.cursor)
            self.palm_hold.reset()
            self.two_hold.reset()
            return
        self.recorder.end_stroke()                      # finger folded: line ends

        if self.palm_hold.update(count_fingers(lm) == 5) and self.recorder.strokes:
            self.start_playback()
        if self.two_hold.update(is_two_fingers(lm)):
            self.clear_all()
            self.set_status('new drawing - point 1 finger to draw')

    # ── Turtles ──────────────────────────────────────────────────
    def other_turtles(self):
        """Names of all turtles except turtle1 - also ones left over from an
        earlier run of this node - found through their /<name>/pose topics."""
        names = set(self.extra)
        for topic, types in self.get_topic_names_and_types():
            parts = topic.strip('/').split('/')
            if (len(parts) == 2 and parts[1] == 'pose' and parts[0] != 'turtle1'
                    and 'turtlesim/msg/Pose' in types):
                names.add(parts[0])
        return names

    def kill_extra_turtles(self):
        """Leave only turtle1 in turtlesim."""
        for name in self.other_turtles():
            if self.kill_cli.service_is_ready():
                req = Kill.Request()
                req.name = name
                self.kill_cli.call_async(req)
            handles = self.extra.pop(name, None)
            if handles is not None:
                pub, sub, cli = handles
                for destroy, h in ((self.destroy_publisher, pub),
                                   (self.destroy_subscription, sub),
                                   (self.destroy_client, cli)):
                    try:
                        destroy(h)
                    except Exception:  # noqa: BLE001
                        pass
            self.poses.pop(name, None)

    def _connect(self, w):
        """Create the topics/service client for a freshly spawned turtle."""
        n = w.name
        pub = self.create_publisher(Twist, f'/{n}/cmd_vel', 10)
        sub = self.create_subscription(
            Pose, f'/{n}/pose', lambda msg, n=n: self.poses.__setitem__(n, msg), 10)
        cli = self.create_client(SetPen, f'/{n}/set_pen')
        self.extra[n] = (pub, sub, cli)
        w.cmd_pub, w.pen_cli, w.ready = pub, cli, True
        w.status = 'ready'

    def _on_spawned(self, w, fut):
        try:
            res = fut.result()
        except Exception as e:  # noqa: BLE001
            res = None
            self.get_logger().error(f'spawn {w.name} failed: {e}')
        if res is None or w not in self.workers:
            w.phase = 'stopped'
            return
        w.name = res.name or w.name
        self._connect(w)

    def start_playback(self):
        self.recorder.end_stroke()
        fs = self.frame_size if self.size_mode == 'camera' else None
        strokes = prepare(self.recorder.strokes, eps=self.eps, frame_size=fs)
        if not strokes:
            self.set_status('nothing to draw')
            return
        for cli, what in ((self.pen_cli, '/turtle1/set_pen'), (self.spawn_cli, '/spawn')):
            if not cli.service_is_ready():
                self.set_status(f'turtlesim {what} not available - is turtlesim running?')
                return
        if 'turtle1' not in self.poses:
            self.set_status('no /turtle1/pose yet')
            return
        if len(strokes) > MAX_TURTLES:
            self.get_logger().warn(f'{len(strokes)} lines - only the first {MAX_TURTLES} are drawn')
            strokes = strokes[:MAX_TURTLES]

        self.halt_workers()
        self.kill_extra_turtles()
        if self.clear_cli.service_is_ready():
            self.clear_cli.call_async(Empty.Request())
        self.publish_path(strokes)

        self.workers = []
        for i, st in enumerate(strokes):
            color = PEN_COLORS[i % len(PEN_COLORS)]
            ap = copy.copy(self.autopilot) if self.autopilot is not None else None
            w = TurtleWorker('turtle1', PlanExecutor([st], autopilot=ap, colors=[color]), color, st)
            self.workers.append(w)
            if i == 0:                                   # turtle1 already exists
                w.cmd_pub, w.pen_cli, w.ready = self.cmd_pub, self.pen_cli, True
                w.status = 'ready'
                continue
            self.spawn_count += 1
            w.name = f'(spawning {self.spawn_count})'
            req = Spawn.Request()
            req.x, req.y, req.theta, req.name = CENTRE, CENTRE, 0.0, ''   # turtlesim picks a free name
            self.spawn_cli.call_async(req).add_done_callback(
                lambda fut, w=w: self._on_spawned(w, fut))

        self.mode = 'PLAYBACK'
        self._t_play = time.monotonic()
        self.stop_hold.reset()
        self.set_status(f'{len(strokes)} turtle(s) drawing - 2 fingers = stop')

    def _send_pen(self, w):
        if w.pen_in_flight or not w.pen_cli.service_is_ready():
            return
        on, color = w.pending_pen
        req = SetPen.Request()
        req.r, req.g, req.b = (int(c) for c in (color or (255, 255, 255)))
        req.width = PEN_WIDTH
        req.off = 0 if on else 1
        w.pen_in_flight = True
        w.pen_cli.call_async(req).add_done_callback(lambda _f, w=w: self._pen_done(w))

    def _pen_done(self, w):
        w.pen_in_flight = False
        w.pending_pen = None
        w.plan.ack_pen()

    def control_loop(self):
        """Runs all the time: turtles draw (PLAYBACK) and then patrol (any mode)."""
        if not self.cleaned_up and self.kill_cli.service_is_ready():
            self.cleaned_up = True
            self.kill_extra_turtles()
        drawing = 0
        for w in self.workers:
            if w.phase == 'stopped':
                continue
            if w.phase == 'draw':
                drawing += 1
            pose = self.poses.get(w.name)
            if not w.ready or pose is None:
                continue
            if w.pending_pen is not None:                # wait for the pen to change
                self._send_pen(w)
                w.cmd_pub.publish(Twist())
                continue
            t = Twist()
            if w.phase == 'draw':
                cmd = w.plan.step(pose.x, pose.y, pose.theta)
                if cmd.pen is not None:
                    w.pending_pen = cmd.pen
                    self._send_pen(w)
                if cmd.done:                             # line drawn -> patrol it
                    w.phase = 'patrol'
                    w.patrol = Patrol(w.points)
                    w.status = 'patrolling'
                    w.cmd_pub.publish(t)
                    continue
                w.status = cmd.status
                t.linear.x, t.angular.z = float(cmd.linear), float(cmd.angular)
            else:                                        # patrol (pen is already up)
                lin, ang = w.patrol.step(pose.x, pose.y, pose.theta)
                t.linear.x, t.angular.z = float(lin), float(ang)
            w.cmd_pub.publish(t)
        if self.mode == 'PLAYBACK' and drawing == 0:
            self.finish_playback()

    def finish_playback(self):
        dt = time.monotonic() - self._t_play
        q = sum(w.plan.stats['q_steps'] for w in self.workers)
        self.mode = 'DRAW'
        self.recorder.clear()
        self.palm_hold.reset()
        self.two_hold.reset()
        self.stop_hold.reset()
        self.set_status(f'drawn by {len(self.workers)} turtle(s) in {dt:.1f} s (Q-agent steps {q})'
                        ' - they keep moving; draw a new one')

    def halt_workers(self):
        for w in self.workers:
            if w.cmd_pub is not None:
                w.cmd_pub.publish(Twist())
            w.phase = 'stopped'

    def stop_turtles(self):
        self.halt_workers()
        self.mode = 'DRAW'
        self.recorder.clear()
        self.palm_hold.reset()
        self.two_hold.reset()
        self.stop_hold.reset()
        self.point.reset()
        self.set_status('stopped - draw a new one')

    def clear_all(self):
        self.recorder.clear()
        self.halt_workers()
        self.kill_extra_turtles()
        self.workers = []
        if self.clear_cli.service_is_ready():
            self.clear_cli.call_async(Empty.Request())
        self.set_status('cleared - draw again')

    def undo(self):
        if self.recorder.strokes:
            self.recorder.strokes.pop()
            self.set_status('undid last line')

    def centre_turtle(self):
        if not self.teleport_cli.service_is_ready():
            return
        self.halt_workers()
        req = SetPen.Request()
        req.off = 1
        self.pen_cli.call_async(req)
        t = TeleportAbsolute.Request()
        t.x, t.y, t.theta = CENTRE, CENTRE, 0.0
        self.teleport_cli.call_async(t)

    def set_status(self, text):
        if text != self.status:
            self.status = text
            self.get_logger().info(text)
            self.status_pub.publish(String(data=text))

    def publish_path(self, strokes):
        msg = Path()
        msg.header.frame_id = 'turtlesim'
        msg.header.stamp = self.get_clock().now().to_msg()
        for st in strokes:
            for x, y in st:
                ps = PoseStamped()
                ps.header = msg.header
                ps.pose.position.x, ps.pose.position.y = float(x), float(y)
                ps.pose.orientation.w = 1.0
                msg.poses.append(ps)
        self.path_pub.publish(msg)

    # ── Display ──────────────────────────────────────────────────
    def _current_action(self, lm):
        """Which row of the on-screen guide is active right now."""
        if self.mode == 'PLAYBACK':
            return 'new' if self.stop_hold.count > 0 else 'turtle'
        if lm is None:
            return None
        if self.pen_down:
            return 'draw'
        if self.palm_hold.count > 0:
            return 'turtle'
        if self.two_hold.count > 0:
            return 'new'
        return 'lift'

    def draw_overlay(self, frame, lm):
        h, w = frame.shape[:2]
        RED, GREEN, YELLOW, WHITE = (40, 40, 255), (60, 220, 60), (0, 220, 255), (255, 255, 255)
        ORANGE = (0, 140, 255)
        font = cv2.FONT_HERSHEY_SIMPLEX

        # 1. lines drawn so far, each in the colour its turtle will use
        for i, st in enumerate(self.recorder.all_strokes()):
            col = bgr(PEN_COLORS[i % len(PEN_COLORS)])
            pts = np.array([[int(x), int(y)] for x, y in st], np.int32).reshape(-1, 1, 2)
            cv2.polylines(frame, [pts], False, (40, 40, 40), 8, cv2.LINE_AA)
            cv2.polylines(frame, [pts], False, col, 4, cv2.LINE_AA)
            if len(st) > 0:                              # line number at its start
                s0 = (int(st[0][0]) - 8, int(st[0][1]) - 10)
                cv2.putText(frame, str(i + 1), s0, font, 0.6, (0, 0, 0), 4)
                cv2.putText(frame, str(i + 1), s0, font, 0.6, col, 2)

        # 2. hand skeleton
        if lm is not None:
            pts = [(int(x), int(y)) for x, y in lm]
            for a, b in HAND_CONNECTIONS:
                cv2.line(frame, pts[a], pts[b], (200, 200, 200), 1)

        # 3. pen cursor on the fingertip + label
        action = self._current_action(lm)
        if self.cursor is not None and self.mode == 'DRAW' and lm is not None:
            c = (int(self.cursor[0]), int(self.cursor[1]))
            if self.pen_down:
                cv2.circle(frame, c, 11, RED, -1)
                cv2.circle(frame, c, 11, WHITE, 2)
                label, col = f'DRAWING line {len(self.recorder.strokes) + 1}', RED
            else:
                cv2.circle(frame, c, 13, GREEN, 3)
                label, col = 'line ended - point to draw', GREEN
            if action == 'turtle':
                label, col = 'HOLD... turtles will draw', GREEN
            elif action == 'new':
                label, col = 'HOLD... new drawing', ORANGE
            cv2.putText(frame, label, (c[0] + 18, c[1] - 14), font, 0.65, (0, 0, 0), 4)
            cv2.putText(frame, label, (c[0] + 18, c[1] - 14), font, 0.65, col, 2)

        # 4. hold-progress rings
        if lm is not None:
            c = (int(lm[9][0]), int(lm[9][1]))
            rings = ((self.stop_hold, ORANGE),) if self.mode == 'PLAYBACK' \
                else ((self.palm_hold, GREEN), (self.two_hold, ORANGE))
            for hold, col in rings:
                if hold.count > 0:
                    cv2.ellipse(frame, c, (45, 45), -90, 0, 360 * hold.progress, col, 6)

        # 5. guide panel, current action highlighted
        rows = [('draw', '1 finger', 'DRAW a line'),
                ('lift', 'fold finger', 'END line'),
                ('turtle', 'open palm 1s', 'TURTLES DRAW'),
                ('new', '2 fingers', 'STOP / NEW')]
        x0, y0, rh = 8, 78, 30
        overlay = frame.copy()
        cv2.rectangle(overlay, (x0, y0), (x0 + 250, y0 + rh * len(rows) + 8), (25, 25, 25), -1)
        cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)
        for k, (key, gesture, meaning) in enumerate(rows):
            y = y0 + 24 + k * rh
            active = key == action
            if active:
                cv2.rectangle(frame, (x0 + 2, y - 20), (x0 + 248, y + 8), ORANGE, -1)
            cv2.putText(frame, f'{gesture:<13}{meaning}', (x0 + 8, y), font, 0.5,
                        WHITE if active else (200, 200, 200), 2 if active else 1)

        # 6. top bar
        cv2.rectangle(frame, (0, 0), (w, 64), (30, 30, 30), -1)
        if self.mode == 'PLAYBACK':
            title, col = f'{len(self.workers)} TURTLES DRAWING  (2 fingers = stop)', (255, 150, 0)
        elif any(w.phase == 'patrol' for w in self.workers):
            title, col = 'AIR DRAW  (turtles moving - 2 fingers = stop)', YELLOW
        else:
            title, col = 'AIR DRAW', YELLOW
        cv2.putText(frame, title, (10, 26), font, 0.7, col, 2)
        info = f'{self.fps:4.1f} fps   lines {len(self.recorder.strokes)}'
        (tw, _), _ = cv2.getTextSize(info, font, 0.5, 1)
        if self.mode == 'DRAW':
            cv2.putText(frame, info, (w - tw - 10, 26), font, 0.5, (200, 200, 200), 1)
        status = self.status if lm is not None or self.mode == 'PLAYBACK' \
            else 'show your hand to the camera'
        cv2.putText(frame, status[:80], (10, 52), font, 0.5, (230, 230, 230), 1)
        cv2.putText(frame, 'keys: d draw  u undo  c clear  r centre  q quit',
                    (10, h - 12), font, 0.45, WHITE, 1)
        cv2.imshow('Air Draw', frame)

        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            raise KeyboardInterrupt
        if self.mode == 'DRAW':
            if key == ord('d'):
                self.start_playback()
            elif key == ord('u'):
                self.undo()
            elif key == ord('c'):
                self.clear_all()
            elif key == ord('r'):
                self.centre_turtle()
        elif key in (ord('c'), ord('x')):
            self.stop_turtles()

    def destroy_node(self):
        self.detector.close()
        cv2.destroyAllWindows()
        super().destroy_node()


def main():
    rclpy.init()
    node = AirDrawNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        for w in node.workers:
            if w.cmd_pub is not None:
                w.cmd_pub.publish(Twist())
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()

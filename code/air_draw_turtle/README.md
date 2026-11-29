# air_draw_turtle: draw in the air, turtles redraw it (ROS 2)

Point your index finger and draw lines in front of the webcam. Hold up an open
palm, and every line gets its own turtle: they all draw at the same time in
turtlesim, at the same size and place you drew them, then keep moving along
their lines.

| Node | Does | Topics / services |
|---|---|---|
| `camera_node` | Reads the webcam (OpenCV), publishes frames | pub `/camera/image_raw` (`sensor_msgs/Image`, bgr8, 15 fps) |
| `air_draw_node` | Tracks the hand (MediaPipe), records lines, spawns one turtle per line, drives them | sub `/camera/image_raw`, `/<turtle>/pose` · pub `/<turtle>/cmd_vel` (20 Hz), `/air_draw/path` (`nav_msgs/Path`), `/air_draw/status` (`std_msgs/String`) · calls `/<turtle>/set_pen`, `/spawn`, `/kill`, `/clear`, `/turtle1/teleport_absolute` |

`<turtle>` is `turtle1` plus `turtle2`, `turtle3`, … which are spawned at run time (at most 8 turtles).

| You do | What happens |
|---|---|
| ☝️ index finger up + move | draw a line (red dot on the fingertip) |
| fold the finger | the line ends; point again elsewhere for a new, separate line |
| 🖐 open palm, hold ~1 s | **every line gets its own turtle**; all draw at once, then patrol their lines |
| ✌️ 2 fingers (or fist) while turtles draw | stop |
| ✌️ 2 fingers, hold ~1 s, while you draw | stop, clear, start a new drawing |

Keys in the camera window: **d** draw now · **u** undo line · **c** clear · **r** turtle1 to centre · **q** quit

How the turtles draw: each line is smoothed (EMA), mapped 1:1 from the camera
picture onto the turtlesim window (kept away from the walls), and simplified to
a few waypoints (Ramer–Douglas–Peucker). turtle1 takes the first line; a new
turtle is spawned in the centre for each further line. With the pen **up**, the
**Q-learning agent from `turtlesim_ql`** drives each turtle to the start of its
line (a P-controller takes over for the last metre, or if the agent stalls for
3 s). With the pen **down**, a P-controller follows the waypoints, turning on
the spot at sharp corners so they stay sharp. Afterwards each turtle lifts its
pen and patrols its line: back and forth for an open line, round and round for
a closed shape.

---

## 1. Install (once)

```bash
sudo apt install python3-opencv
pip3 install mediapipe            # Ubuntu 24.04: add --break-system-packages
```

Copy this folder to `~/ros2_rl_ws/src/air_draw_turtle`, then:

```bash
cd ~/ros2_rl_ws
colcon build --packages-select air_draw_turtle
source install/setup.bash
```

The hand model is downloaded automatically on first run (needs internet). To fetch it in advance:

```bash
mkdir -p ~/.cache/air_draw_turtle
wget -O ~/.cache/air_draw_turtle/hand_landmarker.task \
  https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task
```

The Q-table is looked up in this order: the `qtable_path` parameter,
`share/air_draw_turtle/models/q_table.npy`, then
`~/ros2_rl_ws/src/turtlesim_ql/q_table.npy`. Without one, pen-up travel uses
the P-controller only.

## 2. Run

```bash
ros2 launch air_draw_turtle air_draw.launch.py
```

Or in three terminals:

```bash
ros2 run turtlesim turtlesim_node
ros2 run air_draw_turtle camera_node              # --ros-args -p camera_index:=1 for a USB webcam
ros2 run air_draw_turtle air_draw_node
```

`air_draw_node` parameters (`--ros-args -p name:=value`):

| Parameter | Default | Meaning |
|---|---|---|
| `use_q_transit` | `true` | `false` = P-controller only for pen-up travel |
| `qtable_path` | `''` | path to `q_table.npy` |
| `hold_frames` | `15` | frames a palm / 2-finger command must be held (lower it if tracking runs slower than 15 fps) |
| `simplify_eps` | `0.08` | RDP tolerance, turtlesim units |
| `size_mode` | `camera` | `camera` = same size and place as drawn, `fit` = stretch to fill the window |
| `control_rate` | `20.0` | control loop, Hz |
| `image_topic` | `/camera/image_raw` | input images |
| `show_window` | `true` | show the camera window |

For the report / demo: `rqt_graph`, `ros2 topic hz /camera/image_raw`,
`ros2 topic echo /air_draw/status`.

## 3. Tips for a good demo

* Even, bright light; a plain background behind your hand.
* Draw **slowly** and fairly **big** (half the camera image).
* Keep middle, ring and little fingers folded while drawing; the thumb doesn't matter.
* Good first drawings: star (one line), heart, house (two lines), letters.

## 4. Tests (no ROS needed)

```bash
cd ~/ros2_rl_ws/src/air_draw_turtle && python3 -m pytest test/ -v
```

## Troubleshooting

* **Cannot open camera**: `ls /dev/video*`; in a VM, attach the webcam (Devices → Webcams/USB).
* **`mediapipe has no attribute 'solutions'`**: old tutorial API; recent MediaPipe removed it.
  This package uses the Tasks API.
* **NumPy errors after installing mediapipe**: `pip3 install "numpy<2"`.
* **"turtlesim /spawn not available"**: start turtlesim first (the launch file does).
* **Open palm takes too long**: tracking is slower than 15 fps (6–8 fps in a VM); try `-p hold_frames:=8`.

# pose_robot_control: drive a Gazebo robot with your body and an ESP32 glove

Two ways to command a TurtleBot3 simulated in Gazebo, combined in ROS 2:

1. **Webcam + body pose.** A camera node publishes webcam images. A vision
   node runs MediaPipe Pose and turns arm gestures into velocity commands.
2. **ESP32 + MPU6050 glove.** An ESP32 runs micro-ROS and publishes the
   MPU6050's IMU data over USB. A node turns the hand tilt into velocity
   commands.

A mixer node picks the command for the robot, and sends the robot's state
back to the ESP32, which shows it on its LED.

| Input | Action | Robot |
|---|---|---|
| Webcam | Both arms raised | Forward |
| Webcam | Right arm raised | Turn right |
| Webcam | Left arm raised | Turn left |
| Webcam | **Arms crossed** | **Emergency stop** (also stops the glove) |
| Glove | Tilt hand forward / back | Forward / reverse (speed grows with tilt) |
| Glove | Tilt hand right / left | Turn right / left |
| Glove | Hand flat | Stop |

When both inputs are active, the webcam wins whenever it gives a motion
gesture; otherwise the glove drives. Either input stops by itself if its
data stops arriving for 0.5 s.

```
webcam ─▶ camera_node ─/image_raw─▶ pose_control_node ─/cmd_vel_pose─┐
                                         └─/gesture (ARMS_CROSSED = stop)─┤
ESP32+MPU6050 ─USB serial─▶ micro_ros_agent ─/imu/data_raw─▶          ▼
                    imu_control_node ─/cmd_vel_imu──────────────▶ cmd_mux_node ─/cmd_vel─▶ TurtleBot3 (Gazebo)
ESP32 LED ◀────────────────────────────── /robot_mode ◀─────────────┘
```

This project is inspired by
[MechaMind-Labs/microros-gesture-robot](https://github.com/MechaMind-Labs/microros-gesture-robot)
(MIT licence), which uses an ESP32 + MPU6050 glove to drive a Gazebo robot.
This package adds the webcam and body-pose part required by the assignment,
a command mixer, safety stops, and LED feedback on the ESP32.

## 1. Hardware

| Part | Notes |
|---|---|
| ESP32 DevKit (ESP32-WROOM-32) | Any board that works as "ESP32 Dev Module" |
| MPU6050 module (GY-521) | 3.3 V |
| USB data cable | Not a charge-only cable |
| Webcam | Laptop or USB |

Wiring (MPU6050 → ESP32):

| MPU6050 | ESP32 |
|---|---|
| VCC | 3V3 (not 5 V) |
| GND | GND |
| SDA | GPIO21 |
| SCL | GPIO22 |

Attach the MPU6050 to the back of your hand or a glove, chip side up.

## 2. Flash the ESP32

1. Install the Arduino IDE (2.x) and the **esp32** board package by
   Espressif (Boards Manager). Select board **ESP32 Dev Module**.
2. Download the `micro_ros_arduino` library for Humble from
   https://github.com/micro-ROS/micro_ros_arduino/releases (pick a
   `v2.0.x-humble` release, file `micro_ros_arduino-2.0.x-humble.zip`) and add
   it with *Sketch → Include Library → Add .ZIP Library*.
3. Install **MPU6050_tockn** from the Library Manager.
4. Open `firmware/esp32_imu_microros/esp32_imu_microros.ino` and upload.
5. Keep the sensor still for about 3 s after power-on (gyro calibration).

The on-board LED blinks slowly while it waits for the PC. Once connected it
is **off** when the robot is stopped, **on** when it moves, and **blinks
fast** on emergency stop.

## 3. Install on the PC (Ubuntu 22.04, ROS 2 Humble)

```bash
sudo apt update
sudo apt install ros-humble-desktop ros-humble-cv-bridge ros-humble-turtlesim \
     ros-humble-turtlebot3-gazebo ros-humble-gazebo-ros-pkgs \
     python3-opencv python3-pip python3-colcon-common-extensions python3-rosdep
pip3 install "mediapipe==0.10.14" "numpy<2"
sudo usermod -aG dialout $USER     # serial port access, then log out and in
```

Build the **micro-ROS agent** (once):

```bash
source /opt/ros/humble/setup.bash
mkdir -p ~/microros_ws/src && cd ~/microros_ws
git clone -b humble https://github.com/micro-ROS/micro_ros_setup.git src/micro_ros_setup
sudo rosdep init 2>/dev/null; rosdep update
rosdep install --from-paths src --ignore-src -y
colcon build && source install/setup.bash
ros2 run micro_ros_setup create_agent_ws.sh
ros2 run micro_ros_setup build_agent.sh
source install/setup.bash
```

Build **this package**:

```bash
mkdir -p ~/ros2_ws/src
cp -r pose_robot_control ~/ros2_ws/src/
cd ~/ros2_ws && source /opt/ros/humble/setup.bash
colcon build --packages-select pose_robot_control
```

Add both workspaces to every new terminal:

```bash
echo "source /opt/ros/humble/setup.bash" >> ~/.bashrc
echo "source ~/microros_ws/install/setup.bash" >> ~/.bashrc
echo "source ~/ros2_ws/install/setup.bash" >> ~/.bashrc
```

## 4. Run the full demo

Plug in the ESP32, then:

```bash
ros2 launch pose_robot_control gazebo_esp32.launch.py
```

This starts Gazebo with a TurtleBot3, the micro-ROS agent on `/dev/ttyUSB0`,
the camera node, the pose node, the IMU node and the mixer. The first Gazebo
start can take a minute.

| Launch argument | Default | Meaning |
|---|---|---|
| `serial_port` | `/dev/ttyUSB0` | ESP32 port (some boards use `/dev/ttyACM0`) |
| `use_esp32` | `true` | `false` = webcam only, no agent |
| `source` | `both` | `pose` = webcam only, `imu` = glove only |
| `world` | `empty_world` | or `turtlebot3_world`, `turtlebot3_house` |
| `device_id` | `0` | Webcam index |
| `show_window` | `true` | Annotated camera window |

### Run step by step (good for explaining in class)

```bash
# T1: Gazebo robot
export TURTLEBOT3_MODEL=burger
ros2 launch turtlebot3_gazebo empty_world.launch.py
# T2: ESP32 link (press EN/RESET on the ESP32 if nothing appears)
ros2 run micro_ros_agent micro_ros_agent serial --dev /dev/ttyUSB0 -b 115200
# T3-T6: our nodes
ros2 run pose_robot_control camera_node
ros2 run pose_robot_control pose_control_node --ros-args -p cmd_vel_topic:=cmd_vel_pose -p linear_speed:=0.15 -p angular_speed:=0.8
ros2 run pose_robot_control imu_control_node
ros2 run pose_robot_control cmd_mux_node
```

Check what is happening:

```bash
ros2 node list                 # should show /esp32_imu_glove
ros2 topic hz /imu/data_raw    # ~50 Hz from the ESP32
ros2 topic echo /imu_tilt      # roll (x) and pitch (y) in degrees
ros2 topic echo /gesture
ros2 topic echo /active_source
ros2 topic echo /cmd_vel
rqt_graph
```

### Quick test without Gazebo or ESP32 (turtlesim)

```bash
ros2 launch pose_robot_control pose_control.launch.py
```

## 5. Tuning and troubleshooting

| Problem | Fix |
|---|---|
| `/esp32_imu_glove` not in `ros2 node list` | Check the port (`ls /dev/ttyUSB* /dev/ttyACM*`), the `dialout` group, close the Arduino Serial Monitor, press EN/RESET. |
| Glove forward/back reversed | `invert_pitch: true` in `config/gazebo_params.yaml` |
| Glove left/right reversed | `invert_roll: true` |
| Tilting forward turns the robot | Sensor is rotated 90°: `swap_axes: true` |
| Robot creeps with a flat hand | Raise `deadzone_deg` (e.g. 15) |
| Webcam left/right swapped | `swap_left_right: true` |
| Arm raise not detected | Lower `raise_margin` to 0.2; step back so shoulders are visible |
| Gazebo robot does not move | `ros2 topic echo /cmd_vel`; check `TURTLEBOT3_MODEL=burger` |
| `No module named mediapipe` | `pip3 install "mediapipe==0.10.14" "numpy<2"` |

## 6. Safety

* Arms crossed in front of the camera stops the robot immediately and
  overrides the glove.
* No person in view, no camera images, or no IMU data for 0.5 s → that input
  sends zero velocity.
* Movement gestures must hold for 3 frames before they are used.
* A small tilt dead zone stops the robot when the hand rests.
* Zero velocity is published when the nodes shut down.

## 7. Tests

```bash
cd ~/ros2_ws/src/pose_robot_control
python3 -m pytest test -v      # 34 tests, no ROS or hardware needed
```

## 8. Files

```
pose_robot_control/
├── firmware/esp32_imu_microros/esp32_imu_microros.ino   ESP32 micro-ROS firmware
├── config/gazebo_params.yaml        parameters for the Gazebo + ESP32 demo
├── config/params.yaml               parameters for the turtlesim demo
├── launch/gazebo_esp32.launch.py    full system (Gazebo + ESP32 + webcam)
├── launch/pose_control.launch.py    webcam + turtlesim only
├── models/pose_landmarker_lite.task MediaPipe model (for newer MediaPipe)
├── pose_robot_control/
│   ├── camera_node.py               webcam -> /image_raw
│   ├── pose_control_node.py         /image_raw -> body pose -> /cmd_vel_pose
│   ├── imu_control_node.py          /imu/data_raw -> hand tilt -> /cmd_vel_imu
│   ├── cmd_mux_node.py              chooses the command -> /cmd_vel, /robot_mode
│   ├── gestures.py, imu_tilt.py, mux.py   logic (unit tested)
│   ├── pose_estimator.py, image_utils.py
└── test/                            34 unit tests
```

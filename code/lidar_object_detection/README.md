# lidar_object_detection: find objects in a 3D LiDAR point cloud (ROS 2 Humble)

A 3D LiDAR in Gazebo looks at a scene with boxes and cylinders. A Python
node finds every object in the point cloud and draws a 3D bounding box with
a label around it in RViz.

```
Gazebo 3D LiDAR ──/points──▶ detector node ──▶ /detection/ground   (floor points, grey)
 (or fake_cloud)               │            ──▶ /detection/objects  (object points, coloured per object)
                               │            ──▶ /detection/markers  (3D boxes + labels)
   crop → voxel downsample → RANSAC ground removal → Euclidean clustering → bounding boxes
```

Everything is plain Python + numpy. No PCL, no Open3D, no C++ to compile.

---

## Step 1. Install (Ubuntu 22.04 + ROS 2 Humble), about 2 minutes

```bash
sudo apt update
sudo apt install -y ros-humble-gazebo-ros-pkgs ros-humble-rviz2 python3-numpy python3-colcon-common-extensions
```

(If you already did the pose_robot_control project, you probably have all of these.)

## Step 2. Build

```bash
mkdir -p ~/lidar_ws/src
cd ~/lidar_ws/src
unzip ~/Downloads/lidar_object_detection.zip      # creates ~/lidar_ws/src/lidar_object_detection
cd ~/lidar_ws
source /opt/ros/humble/setup.bash
colcon build --symlink-install
source install/setup.bash
```

Every new terminal needs:
`source /opt/ros/humble/setup.bash && source ~/lidar_ws/install/setup.bash`

## Step 3. Run the quick test first (no Gazebo, 10 seconds)

```bash
ros2 launch lidar_object_detection fake_demo.launch.py
```

RViz opens. You should see a grey floor, coloured points for 4 objects, and
a transparent box with a label on each object. The fake cloud imitates the
Gazebo LiDAR (same beams, same objects, 1 cm noise). For a denser rotating
scene: `ros2 run lidar_object_detection fake_cloud --ros-args -p mode:=dense`.
The terminal prints lines like:

```
23040 pts -> ... after crop+voxel, ... ground, 4 objects [.. ms] #0 box-like object at (3.0, 1.0), ...
```

If this works, your install is fine. Press Ctrl+C.

## Step 4. Run the real demo (Gazebo + 3D LiDAR)

```bash
ros2 launch lidar_object_detection gazebo_demo.launch.py
```

The first start can take 1 to 2 minutes while Gazebo loads the ground
plane and sun models. You get:

- **Gazebo**: a LiDAR on a 1 m pole (blue rays), a red box, a blue box, a
  green cylinder, a yellow cylinder.
- **RViz**: the floor in grey, each object in its own colour, a box + label
  around each one. 4 objects.

**Live trick for the instructor:** in Gazebo, click the Translate tool (or
press `T`), drag a box to a new place. The box in RViz follows it. You can
also add a new shape from the Gazebo top toolbar (box / sphere / cylinder),
put it near the sensor, and a new detection appears.

If Gazebo does not start (black screen, crash), use the Step 3 demo. It runs
the exact same detector, only the input is synthetic.

## Step 5. Useful commands to show

```bash
ros2 node list                         # /lidar_detector, /gazebo, /rviz2
ros2 topic list                        # /points, /detection/...
ros2 topic hz /points                  # about 10 Hz from the LiDAR
ros2 topic echo /detection/markers --once
rqt_graph                              # picture of the node graph
```

Change a parameter live, for example make the clustering stricter:

```bash
ros2 param set /lidar_detector cluster_tolerance 0.05
ros2 param set /lidar_detector cluster_tolerance 0.15   # back to normal
```

In RViz, tick **Raw cloud (/points)** to show the original data before
processing.

---

## How it works (what to say if asked)

The code is in `lidar_object_detection/detection_core.py`. One function per step.

**What is a point cloud?** A list of 3D points (x, y, z). The LiDAR sends a
laser beam in many directions (here 720 horizontal × 32 vertical = 23,040
beams, 10 times per second) and measures how far each beam goes. Each hit
is one point. In ROS 2 this is the message `sensor_msgs/PointCloud2`.

**1. Crop (region of interest).** Throw away invalid points (NaN/inf), points
where the beam hit nothing (at max range), points too close to the sensor
(hits on itself), and anything outside a box around us. Less data, less
noise.

**2. Voxel grid downsampling.** Divide space into small cubes (voxels, 5 cm).
All points in one cube are replaced by their average. The shape stays the
same, but there are far fewer points, so everything after this is faster.
Bigger voxel = faster but less detail.

**3. RANSAC ground removal.** The floor is the biggest flat surface, and if we
keep it, all objects would be "connected" through the floor into one giant
cluster. RANSAC (RANdom SAmple Consensus):
1. pick 3 random points, compute the plane through them (ax + by + cz + d = 0);
2. count the points closer than 5 cm to this plane (the "inliers");
3. repeat 100 times, keep the plane with the most inliers.

We also only accept planes whose normal points up, so a box side is never
taken as the floor. RANSAC is robust: outliers (the objects) don't disturb
the fit, unlike least squares.

**4. Euclidean clustering.** After removing the floor, the remaining points are
separate "islands". Two points belong to the same object if you can walk
from one to the other in steps shorter than 15 cm (`cluster_tolerance`).
We put points into a grid of 15 cm cells and flood fill over neighbouring
occupied cells (like connected components / the paint bucket tool, but in
3D). Clusters with fewer than 10 points are ignored as noise. This is the
same idea as PCL's `EuclideanClusterExtraction` and close to DBSCAN.

**5. Bounding box + label.** For each cluster: min and max x, y, z give an
axis aligned box (center + size). A simple rule names it: much taller than
wide = "tall object", much wider than tall = "flat object", else
"box-like object". Boxes are published as `visualization_msgs/MarkerArray`
for RViz.

**Why the boxes are a bit smaller than the real objects in Gazebo:** the LiDAR
only sees the side facing it, so the back half of each object is missing
(self-occlusion).

**Parameters (`ros2 param list /lidar_detector`):**

| Parameter | Default | Meaning |
|---|---|---|
| `voxel_size` | 0.05 m | Downsampling cube size |
| `ground_threshold` | 0.05 m | Max distance to the plane to count as floor |
| `cluster_tolerance` | 0.15 m | Max gap between points of the same object |
| `min_cluster_size` | 10 | Smaller clusters are noise |
| `max_range` | 7.0 m | Ignore points further than this |
| `input_topic` | /points | Point cloud topic (change for an RGBD camera, e.g. /camera/depth/points) |

**Relation to the libraries the instructor mentioned:**
`mikeferguson/simple_grasping` does the same pipeline in C++ with PCL
(find the table plane with RANSAC, cluster the objects on top, fit boxes
for grasping). `louislelay/lidar_detection` also uses ground segmentation +
clustering on LiDAR data. This package implements the same steps in Python
so each step is easy to read.

## Files

```
lidar_object_detection/
├── lidar_object_detection/
│   ├── detection_core.py    # the algorithm (crop, voxel, RANSAC, clustering, boxes)
│   ├── detector_node.py     # ROS 2 node: /points in, ground/objects/markers out
│   ├── fake_cloud_node.py   # backup: fake LiDAR cloud on /points (same scene as Gazebo)
│   └── cloud_utils.py       # PointCloud2 <-> numpy
├── launch/gazebo_demo.launch.py, fake_demo.launch.py
├── worlds/objects.world     # Gazebo: 3D LiDAR + 2 boxes + 2 cylinders
├── rviz/detection.rviz
└── test/test_detection_core.py   # run: python3 -m pytest test
```

## Troubleshooting

- **RViz shows nothing:** Fixed Frame must be `lidar_link` (top left). Check
  `ros2 topic hz /points`.
- **`package 'gazebo_ros' not found`:** `sudo apt install ros-humble-gazebo-ros-pkgs`.
- **Gazebo stuck loading:** first start downloads models; wait or run
  `killall gzserver gzclient` and try again. Or use the fake demo.
- **Objects merge into one box:** lower `cluster_tolerance` (e.g. 0.1).
- **One object split into several boxes:** raise `cluster_tolerance` (e.g. 0.25).

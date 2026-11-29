# Tutorial: LiDAR object detection in ROS 2 with louislelay/lidar_detection

ROS 2 Humble, Ubuntu 22.04. Total time: about 75 minutes.

**What we build:** a simulated 3D LiDAR in Gazebo produces a point cloud (thousands of x, y, z points).
We clean it, remove the floor, group the remaining points into objects, and draw a box around each object in RViz.

```
Gazebo LiDAR --/points--> [1 voxel filter] -> [2 RANSAC ground removal] -> [3 Euclidean clustering] -> [4 bounding boxes] --/bounding_boxes--> RViz
```

The repo `louislelay/lidar_detection` has one node per step. Each node includes all the steps before it,
so you can run them side by side and see what every step adds.

---

## Part 1. Install, clone, build (15 min)

```bash
sudo apt update
sudo apt install -y git ros-humble-pcl-ros ros-humble-pcl-conversions ros-humble-gazebo-ros-pkgs ros-humble-rviz2

mkdir -p ~/lidar_ws/src && cd ~/lidar_ws/src
git clone https://github.com/louislelay/lidar_detection.git

cd ~/lidar_ws
source /opt/ros/humble/setup.bash
colcon build --packages-select lidar_detection     # 2-5 min. If the laptop freezes: MAKEFLAGS=-j2 colcon build ...
source install/setup.bash
```

Checkpoint: `ros2 pkg executables lidar_detection` lists `preprocessor_node`, `ground_removal_node`,
`cluster_extraction_node`, `bounding_box_node`.

The algorithm is in about 100 lines. Skim these files:
- `src/pcl_preprocessor/filter.cpp`: voxel grid
- `src/pcl_ground_removal/ground_removal.cpp`: RANSAC
- `src/pcl_cluster_extraction/cluster_extraction.cpp`: Euclidean clustering
- `src/pcl_bounding_box/bounding_box.cpp`: boxes

Note: the repo README says the topic is `input_pointcloud`, but the code uses **`input_pcl`** / **`output_pcl`**.

## Part 2. A 3D LiDAR in Gazebo (15 min)

Save `lidar_world.world` (next to this file) as `~/lidar_ws/lidar_world.world`. The important lines are in the
`<sensor name="lidar" type="ray">` block:

| Line | Meaning |
|---|---|
| `horizontal samples 720` | 720 beams around 360 deg (one every 0.5 deg) |
| `vertical samples 32, -0.52 to -0.13 rad` | 32 layers pointing down (-30 to -7.5 deg), so every beam hits the floor and there are no empty points |
| `range max 8.0` | maximum distance 8 m |
| `noise stddev 0.01` | 1 cm of noise, like a real sensor (**needed in Part 4**) |
| `libgazebo_ros_ray_sensor.so`, `output_type sensor_msgs/PointCloud2`, `~/out:=/points` | publishes on ROS topic **/points**, frame **lidar_link** |

Objects: red box (3, 1), blue box (2.5, -1.5), green cylinder (4, -0.2), yellow cylinder (-2.5, 2). The LiDAR sits on a 1 m pole at (0, 0).

```bash
# terminal 1
source /opt/ros/humble/setup.bash
ros2 launch gazebo_ros gazebo.launch.py world:=$HOME/lidar_ws/lidar_world.world

# terminal 2
ros2 topic hz /points                          # ~10 Hz
ros2 topic echo /points --field width --once   # 23040 = 720 x 32

# terminal 3: announce the lidar_link frame (TF), keep it running
ros2 run tf2_ros static_transform_publisher --z 1.0 --frame-id world --child-frame-id lidar_link

# terminal 4
rviz2 -f lidar_link      # Add > By topic > /points > PointCloud2 (Size 0.03)
```

Checkpoint: rings of points on the floor and the 4 object shapes. The back side of each object is missing (occlusion).

## Part 3. Run the pipeline step by step (20 min)

Use a new terminal for each command and start each with `source ~/lidar_ws/install/setup.bash`.

**Step 1: voxel grid downsampling**
```bash
ros2 run lidar_detection preprocessor_node --ros-args -r input_pcl:=/points -r output_pcl:=/step1_filtered
```
RViz: add `/step1_filtered`. You see the same shapes on an even 10 cm grid, about 11,000 points instead of 23,040.
*What it does:* space is split into 10 cm cubes (voxels). All points inside one cube are replaced by their average,
so the shape stays the same with fewer points and every later step is faster. (`setLeafSize(0.1, 0.1, 0.1)`)

**Step 2: RANSAC ground removal**
```bash
ros2 run lidar_detection ground_removal_node --ros-args -r input_pcl:=/points -r output_pcl:=/step2_no_ground
```
You see the objects **plus many small floor patches** (we fix this in Part 4).
*What it does:* RANSAC (RANdom SAmple Consensus) picks 3 random points, makes the plane through them
(ax + by + cz + d = 0), and counts the points closer than a threshold (inliers). It repeats this and keeps the plane
with the most inliers. The floor is the biggest plane. `setNegative(true)` keeps everything that is NOT the floor.
It is robust: the objects are outliers and do not pull the plane, unlike least squares.

**Step 3: Euclidean clustering**
```bash
ros2 run lidar_detection cluster_extraction_node --ros-args -r input_pcl:=/points -r output_pcl:=/step3_clusters
```
The terminal prints `Extracted N clusters`, with N much more than 4 (the floor patches count as clusters).
The node publishes each cluster separately on the same topic, so set **Decay Time = 0.2** in RViz to see them all.
*What it does:* points closer than 0.2 m belong to the same object. Groups grow from neighbour to neighbour, and a
KD-tree finds the neighbours fast. Groups with fewer than 5 or more than 200 points are dropped. (`ClusterExtraction(0.2, 5, 200)`)

**Step 4: bounding boxes**
```bash
ros2 run lidar_detection bounding_box_node --ros-args -r input_pcl:=/points
```
RViz: add `/bounding_boxes` as a MarkerArray. You get green boxes on the 4 objects **plus flat boxes on the floor**.
*What it does:* `pcl::getMinMax3D` finds the min and max x, y, z of each cluster. The 8 corners become a cube drawn with 12 lines (`LINE_LIST` marker).

## Part 4. Fix the floor boxes: tune RANSAC (10 min)

Why it happens: the ground threshold is **0.01 m**, but the sensor noise is also **0.01 m**, so many floor points end up
more than 1 cm from the plane and become fake objects. **Rule: the threshold must be bigger than the sensor noise.**
Use 0.05 m, which is still much smaller than any object.

```bash
cd ~/lidar_ws/src/lidar_detection
grep -rn "GroundRemoval>(0.01)" src                       # 3 node files
sed -i 's/GroundRemoval>(0.01)/GroundRemoval>(0.05)/' src/*/node.cpp
cd ~/lidar_ws && colcon build --packages-select lidar_detection && source install/setup.bash
```
Restart the nodes. In RViz, untick and re-tick MarkerArray to clear the old boxes.
Checkpoint: `Extracted 4 clusters` and exactly 4 boxes. (In a simulation of this LiDAR, 0.01 gave about 50 clusters and 0.05 gave 4.)

Live trick: in Gazebo press **T** and drag a box (keep it 2-5 m from the sensor). Its RViz box follows it.

| Parameter (in code) | Value | Bigger | Smaller |
|---|---|---|---|
| `setLeafSize` (filter.cpp) | 0.1 m | faster, less detail | slower, more detail |
| `GroundRemoval(...)` | 0.05 m | the bottom of objects is eaten as floor | floor patches remain |
| cluster tolerance | 0.2 m | close objects merge | one object splits into pieces |
| min / max cluster size | 5 / 200 | | a very close object has > 200 points and disappears |

## Part 5. The demo (what to show and say)

1. Gazebo: the LiDAR and 4 objects. "A simulated 32-line LiDAR publishes PointCloud2 on /points at 10 Hz."
2. RViz `/points`: "the raw point cloud, 23,040 points per scan."
3. `/step1_filtered`: voxel grid. `/step2_no_ground`: RANSAC.
4. `rqt_graph`: the node graph.
5. The terminal with `Extracted 4 clusters` and the 4 boxes in RViz.
6. Drag an object in Gazebo, and the box follows it.
7. Tell the story of Part 4: "with a 1 cm threshold I got about 50 false objects because the sensor noise is 1 cm; I raised it to 5 cm and got exactly 4."

If Gazebo is slow (VirtualBox): `export LIBGL_ALWAYS_SOFTWARE=1` before launching. A rate of about 5 Hz is fine.

### Likely questions

- **What is a point cloud / PointCloud2?** A list of 3D points measured by the sensor. `sensor_msgs/PointCloud2` stores them as a binary array with fields x, y, z (+ intensity).
- **Why downsample?** RANSAC and clustering get slower with more points. Averaging per voxel also reduces noise and makes the density even (near the sensor the points are much denser).
- **Why remove the ground first?** Every object touches the floor. If the floor stays, clustering connects all objects through it into one huge cluster.
- **Why RANSAC and not least squares?** Least squares uses all points, so the objects (outliers) would tilt the plane. RANSAC only scores how many points agree with a plane, so outliers are ignored.
- **How many RANSAC iterations?** Enough that at least one random sample is 3 floor points. The floor is most of the points, so a few dozen iterations are enough (PCL default max is 50).
- **Euclidean clustering vs. DBSCAN vs. k-means?** Euclidean clustering is like DBSCAN with min_samples = 1: it is distance based, so you don't need to know the number of objects. k-means needs k in advance.
- **Why is a box smaller than the real object?** The LiDAR only sees the faces turned towards it (occlusion), so the back is missing.
- **Limitations?** The boxes are axis aligned (not rotated). There is no class label (car, person...). Objects touching each other merge. Very close objects can exceed the 200 point limit. Below 1.7 m the lowest beam does not reach the floor, so near objects are only partly seen.
- **How would you improve it?** Oriented boxes (PCA), tracking between frames (Kalman filter), classification with a neural network (PointNet, PointPillars), and ROS parameters instead of hard-coded values.
- **What about simple_grasping (mikeferguson)?** It is the same pipeline for an RGBD camera looking at a table, for a robot arm: voxel filter, RANSAC to find the table ("support surface"), Euclidean clustering of the points above the table, then it fits a box or cylinder shape to each object and plans grasps for a gripper. It subscribes to `/head_camera/depth_registered/points`, transforms the cloud into `base_link` with TF, and offers a `find_objects` action. Parameters: `cluster_tolerance` (0.01 m), `cluster_min_size` (50), `voxel_leaf_size` (0.005 m). The values are much smaller than ours because a depth camera at 1 m is much denser and the objects are small (cups, boxes).
- **LiDAR vs. RGBD?** LiDAR: long range (tens of metres), works in sunlight, sparse. RGBD camera: short range (< 3-5 m), dense, has colour, cheaper.

## Troubleshooting

| Problem | Fix |
|---|---|
| `package 'gazebo_ros' not found` | `sudo apt install ros-humble-gazebo-ros-pkgs` |
| `Could not find a package configuration file provided by "pcl_ros"` | `sudo apt install ros-humble-pcl-ros ros-humble-pcl-conversions` |
| Build freezes the laptop | `MAKEFLAGS=-j2 colcon build --packages-select lidar_detection` |
| Gazebo stuck or black | wait for the first model download; `killall gzserver gzclient` and retry |
| `ros2 topic hz /points` prints nothing | Gazebo is paused (press Play) or the world path is wrong |
| RViz shows nothing / "Frame [lidar_link] does not exist" | set Fixed Frame to `lidar_link` exactly |
| Old boxes stay in RViz | untick and re-tick the MarkerArray display |
| `No ground plane detected` warning | normal for one frame. If constant, check the /points data |
| Node runs but nothing comes out | you forgot `-r input_pcl:=/points` |

## Backup plan

If Gazebo does not work (common in VirtualBox), publish a fake LiDAR cloud on `/points` from the ready package
`lidar_object_detection.zip` (one folder up). It ray-casts the same 4 objects with the same 720 x 32 beams and 1 cm noise,
so all the steps and checkpoints above stay the same (about 50 clusters with 0.01, 4 with 0.05):

```bash
cd ~/lidar_ws/src && unzip ~/Downloads/lidar_object_detection.zip
cd ~/lidar_ws && colcon build --packages-select lidar_object_detection && source install/setup.bash
ros2 run lidar_object_detection fake_cloud        # instead of Gazebo; then run the Part 3 nodes as usual
```

The first thing to try in VirtualBox is `export LIBGL_ALWAYS_SOFTWARE=1` before launching Gazebo.

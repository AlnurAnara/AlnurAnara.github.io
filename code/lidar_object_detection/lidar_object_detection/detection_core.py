"""Point cloud object detection pipeline in plain numpy (no PCL, no Open3D).

Steps (each one is a function below):
  1. crop_points        - keep only points inside a box around the sensor
  2. voxel_downsample   - one point per small cube (voxel) -> fewer points
  3. ransac_ground      - find the floor plane with RANSAC and remove it
  4. euclidean_clusters - group points that are close together = objects
  5. bounding_box       - min/max corners of every cluster
"""
import numpy as np


def crop_points(points, x_lim=(-8.0, 8.0), y_lim=(-8.0, 8.0), z_lim=(-2.0, 2.0),
                max_range=7.0):
    """Remove NaN/inf points, 'no return' points at max range, and points
    outside the region of interest."""
    p = points[np.all(np.isfinite(points), axis=1)]
    p = p[np.linalg.norm(p, axis=1) < max_range]
    m = ((p[:, 0] > x_lim[0]) & (p[:, 0] < x_lim[1]) &
         (p[:, 1] > y_lim[0]) & (p[:, 1] < y_lim[1]) &
         (p[:, 2] > z_lim[0]) & (p[:, 2] < z_lim[1]))
    # also drop points that sit right on the sensor (self hits)
    m &= np.linalg.norm(p[:, :2], axis=1) > 0.3
    return p[m]


def voxel_downsample(points, voxel=0.05):
    """Split space into cubes of size `voxel` and keep the mean point of each cube."""
    if len(points) == 0:
        return points
    keys = np.floor(points / voxel).astype(np.int64)
    _, inverse, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
    inverse = inverse.reshape(-1)
    sums = np.zeros((len(counts), 3))
    np.add.at(sums, inverse, points)
    return sums / counts[:, None]


def ransac_ground(points, dist_thresh=0.05, iterations=100, min_up=0.85, rng=None):
    """Fit the plane with most inliers whose normal points up (the floor).

    Repeat: pick 3 random points -> plane through them -> count points closer
    than dist_thresh. Keep the plane with the most points.
    Returns (ground_mask, plane) where plane = (a, b, c, d) for ax+by+cz+d=0.
    """
    rng = rng or np.random.default_rng(0)
    n = len(points)
    best_mask = np.zeros(n, dtype=bool)
    best_plane = None
    if n < 3:
        return best_mask, best_plane
    for _ in range(iterations):
        a, b, c = points[rng.choice(n, 3, replace=False)]
        normal = np.cross(b - a, c - a)
        norm = np.linalg.norm(normal)
        if norm < 1e-9:
            continue  # the 3 points are on a line
        normal /= norm
        if abs(normal[2]) < min_up:
            continue  # not horizontal -> a wall or a box side, not the floor
        d = -normal.dot(a)
        mask = np.abs(points @ normal + d) < dist_thresh
        if mask.sum() > best_mask.sum():
            best_mask, best_plane = mask, (*normal, d)
    return best_mask, best_plane


def euclidean_clusters(points, tolerance=0.15, min_size=10, max_size=20000):
    """Group points: two points are in the same object if a chain of points
    with gaps < tolerance connects them.

    Fast version: put points into grid cells of size `tolerance`, then flood
    fill over neighbouring occupied cells (like connected components in an image).
    Returns a list of index arrays, one per cluster, biggest first.
    """
    if len(points) == 0:
        return []
    cells = np.floor(points / tolerance).astype(np.int64)
    cell_to_pts = {}
    for i, c in enumerate(map(tuple, cells)):
        cell_to_pts.setdefault(c, []).append(i)
    offsets = [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)]
    visited = set()
    clusters = []
    for start in cell_to_pts:
        if start in visited:
            continue
        visited.add(start)
        stack, members = [start], []
        while stack:
            c = stack.pop()
            members.extend(cell_to_pts[c])
            for dx, dy, dz in offsets:
                nb = (c[0] + dx, c[1] + dy, c[2] + dz)
                if nb in cell_to_pts and nb not in visited:
                    visited.add(nb)
                    stack.append(nb)
        if min_size <= len(members) <= max_size:
            clusters.append(np.array(members))
    clusters.sort(key=len, reverse=True)
    return clusters


def bounding_box(points):
    """Axis aligned box: returns (center, size)."""
    lo, hi = points.min(axis=0), points.max(axis=0)
    return (lo + hi) / 2.0, np.maximum(hi - lo, 0.02)


def classify(size):
    """Tiny rule-based label from the box size (good enough for a demo)."""
    w, d, h = size
    if h > 1.5 * max(w, d):
        return 'tall object'
    if h < 0.5 * max(w, d):
        return 'flat object'
    return 'box-like object'


def detect(points, crop=None, voxel=0.05, ground_thresh=0.05,
           cluster_tol=0.15, min_cluster=10, max_cluster=20000):
    """Run the whole pipeline. Returns dict with intermediate results."""
    crop = crop or {}
    p = crop_points(points, **crop)
    p = voxel_downsample(p, voxel)
    ground_mask, plane = ransac_ground(p, ground_thresh)
    objects = p[~ground_mask]
    clusters = euclidean_clusters(objects, cluster_tol, min_cluster, max_cluster)
    boxes = []
    for idx in clusters:
        center, size = bounding_box(objects[idx])
        boxes.append({'center': center, 'size': size, 'n_points': len(idx),
                      'label': classify(size)})
    return {'filtered': p, 'ground': p[ground_mask], 'objects': objects,
            'clusters': [objects[i] for i in clusters], 'boxes': boxes,
            'plane': plane}


def make_synthetic_scene(rng=None, noise=0.01):
    """Fake LiDAR-like scene: floor 1 m below the sensor + 2 boxes + 1 cylinder.
    Used by the fake_cloud node and the tests."""
    rng = rng or np.random.default_rng()
    z0 = -1.0  # floor height in the sensor frame (sensor mounted 1 m high)
    pts = []
    # floor 10 x 10 m
    g = rng.uniform(-5, 5, size=(15000, 2))
    pts.append(np.c_[g, np.full(len(g), z0)])

    def box(cx, cy, sx, sy, sz, n=2500):
        # random points on the surface of a box sitting on the floor
        u = rng.uniform(-0.5, 0.5, size=(n, 3)) * [sx, sy, sz]
        face = rng.integers(0, 5, n)  # 4 sides + top
        u[face == 0, 0] = sx / 2
        u[face == 1, 0] = -sx / 2
        u[face == 2, 1] = sy / 2
        u[face == 3, 1] = -sy / 2
        u[face == 4, 2] = sz / 2
        return u + [cx, cy, z0 + sz / 2]

    def cylinder(cx, cy, r, h, n=2500):
        a = rng.uniform(0, 2 * np.pi, n)
        z = rng.uniform(0, h, n)
        return np.c_[cx + r * np.cos(a), cy + r * np.sin(a), z0 + z]

    pts.append(box(3.0, 1.0, 0.6, 0.6, 0.6))
    pts.append(box(2.5, -1.5, 1.0, 0.5, 0.4))
    pts.append(cylinder(4.0, -0.2, 0.2, 1.2))
    p = np.vstack(pts)
    return p + rng.normal(0, noise, p.shape)


def make_lidar_scene(step=0.01):
    """Ray-cast the same scene as worlds/objects.world with the same LiDAR
    (720 x 32 beams, -30..-7.5 deg, 1 m high, 8 m range). Returns the clean
    ranges as points (no noise); add noise per frame. Takes about 1 s."""
    h = np.linspace(-np.pi, np.pi, 720, endpoint=False)
    v = np.linspace(-0.52, -0.13, 32)
    H, V = np.meshgrid(h, v)
    d = np.stack([np.cos(V) * np.cos(H), np.cos(V) * np.sin(H), np.sin(V)], -1).reshape(-1, 3)

    def box(p, c, s, yaw):
        q = p[:, :2] - np.array(c)
        cy, sy = np.cos(-yaw), np.sin(-yaw)
        x = q[:, 0] * cy - q[:, 1] * sy
        y = q[:, 0] * sy + q[:, 1] * cy
        return (abs(x) < s[0] / 2) & (abs(y) < s[1] / 2) & (p[:, 2] < -1 + s[2])

    def cyl(p, c, r, hgt):
        return (np.hypot(p[:, 0] - c[0], p[:, 1] - c[1]) < r) & (p[:, 2] < -1 + hgt)

    rng_out = np.full(len(d), 8.0)
    alive = np.ones(len(d), bool)
    for t in np.arange(0.3, 8.0, step):
        p = d[alive] * t
        hit = ((p[:, 2] <= -1) | box(p, (3, 1), (.6, .6, .6), 0) |
               box(p, (2.5, -1.5), (1, .5, .4), .4) | cyl(p, (4, -.2), .2, 1.2) |
               cyl(p, (-2.5, 2), .35, .8))
        idx = np.flatnonzero(alive)[hit]
        rng_out[idx] = t
        alive[idx] = False
        if not alive.any():
            break
    return d * rng_out[:, None]

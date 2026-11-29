import time

import numpy as np

from lidar_object_detection.detection_core import detect, make_synthetic_scene


def test_finds_three_objects():
    scene = make_synthetic_scene(np.random.default_rng(1))
    t = time.time()
    res = detect(scene)
    dt = time.time() - t
    print(f'{len(scene)} pts -> {len(res["filtered"])} after voxel, '
          f'{len(res["boxes"])} objects in {dt*1000:.0f} ms')
    for b in res['boxes']:
        print(np.round(b['center'], 2), np.round(b['size'], 2), b['label'])
    assert len(res['boxes']) == 3
    truth = np.array([(3.0, 1.0), (2.5, -1.5), (4.0, -0.2)])
    for b in res['boxes']:
        assert np.min(np.linalg.norm(truth - b['center'][:2], axis=1)) < 0.15
    a, b, c, d = res['plane']
    assert abs(-d / c - (-1.0)) < 0.05  # floor at z = -1

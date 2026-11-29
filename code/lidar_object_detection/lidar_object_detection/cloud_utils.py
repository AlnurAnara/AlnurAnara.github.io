"""PointCloud2 <-> numpy helpers (written by hand so they work on any ROS 2 distro)."""
import numpy as np
from sensor_msgs.msg import PointCloud2, PointField

_DTYPES = {PointField.INT8: 'i1', PointField.UINT8: 'u1', PointField.INT16: 'i2',
           PointField.UINT16: 'u2', PointField.INT32: 'i4', PointField.UINT32: 'u4',
           PointField.FLOAT32: 'f4', PointField.FLOAT64: 'f8'}


def cloud_to_xyz(msg):
    """PointCloud2 -> (N, 3) float array with x, y, z."""
    fields = {f.name: f for f in msg.fields}
    endian = '>' if msg.is_bigendian else '<'
    dtype = np.dtype({
        'names': ['x', 'y', 'z'],
        'formats': [endian + _DTYPES[fields[n].datatype] for n in 'xyz'],
        'offsets': [fields[n].offset for n in 'xyz'],
        'itemsize': msg.point_step,
    })
    n = msg.width * msg.height
    raw = np.frombuffer(bytes(msg.data), dtype=dtype, count=n)
    return np.stack([raw['x'], raw['y'], raw['z']], axis=1).astype(np.float64)


def xyz_to_cloud(points, header, intensity=None):
    """(N, 3) array (+ optional intensity per point) -> PointCloud2."""
    names = ['x', 'y', 'z'] + (['intensity'] if intensity is not None else [])
    data = np.zeros(len(points), dtype=[(n, 'f4') for n in names])
    data['x'], data['y'], data['z'] = points[:, 0], points[:, 1], points[:, 2]
    if intensity is not None:
        data['intensity'] = intensity
    msg = PointCloud2()
    msg.header = header
    msg.height = 1
    msg.width = len(points)
    msg.fields = [PointField(name=n, offset=4 * i, datatype=PointField.FLOAT32, count=1)
                  for i, n in enumerate(names)]
    msg.is_bigendian = False
    msg.point_step = 4 * len(names)
    msg.row_step = msg.point_step * len(points)
    msg.is_dense = True
    msg.data = data.tobytes()
    return msg

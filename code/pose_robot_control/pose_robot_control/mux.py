"""Command arbitration between the webcam (body pose) and the ESP32 glove.

Rules, in priority order:
 1. Arms crossed in front of the camera = EMERGENCY STOP. It overrides
    everything, including the glove, until the arms are lowered.
 2. In 'both' mode the camera wins whenever it gives a motion command;
    otherwise the glove command is used.
 3. A source whose last message is older than the timeout counts as zero.
"""

MODE_STOPPED = 0
MODE_MOVING = 1
MODE_EMERGENCY = 2

SOURCES = ('pose', 'imu', 'both')


def _is_zero(cmd):
    return cmd is None or (abs(cmd[0]) < 1e-6 and abs(cmd[1]) < 1e-6)


def arbitrate(source, pose_cmd, imu_cmd, emergency):
    """Return ((linear, angular), active_source, mode).

    pose_cmd / imu_cmd are (linear, angular) or None when stale.
    """
    if emergency:
        return (0.0, 0.0), 'emergency', MODE_EMERGENCY
    if source not in SOURCES:
        source = 'both'
    if source in ('pose', 'both') and not _is_zero(pose_cmd):
        return tuple(pose_cmd), 'pose', MODE_MOVING
    if source in ('imu', 'both') and not _is_zero(imu_cmd):
        return tuple(imu_cmd), 'imu', MODE_MOVING
    return (0.0, 0.0), 'none', MODE_STOPPED

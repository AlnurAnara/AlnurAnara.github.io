"""EVE's servos, driven straight from the Raspberry Pi 5 pins (no servo board).

Two ways to make the servo pulses (SERVO_BACKEND in config.py):
    hardware  RP1 PIO PWM, one `dtoverlay=pwm-pio,gpio=N` line per servo (setup_pi.sh adds them).
              Steady pulses, no jitter. Default.
    software  lgpio timed pulses. Needs no overlay, but the servos may twitch a little.
If "hardware" isn't available, EVE falls back to "software" by itself.

Positions are -100..100:  -100 = min_us,  0 = center_us,  100 = max_us  (per servo, in config.SERVOS).
Motions are lists of (seconds, {servo: position}) in config.MOTIONS.
"""
import math
import re
import threading
import time
from pathlib import Path

import config

PWM_ROOT = Path("/sys/class/pwm")
PERIOD_NS = 20_000_000          # 50 Hz, standard servo frame
STEP_SECONDS = 0.02             # motion smoothness: one update per frame
ABS_MIN_US, ABS_MAX_US = 500, 2500   # B13DLM V2 datasheet range; never go outside it


# ---------------------------------------------------------------- hardware PWM (pwm-pio)

def _write(path, value, tries=50):
    """Write to a sysfs file, waiting a moment if udev hasn't fixed permissions yet."""
    for _ in range(tries):
        try:
            path.write_text(str(value))
            return
        except (PermissionError, FileNotFoundError):
            time.sleep(0.02)
    path.write_text(str(value))   # last try: let the real error show


def pwm_chips():
    """All PWM chips: [(number, device path, is_pio)]."""
    chips = []
    for c in PWM_ROOT.glob("pwmchip*"):
        dev = str((c / "device").resolve())
        chips.append((int(c.name[len("pwmchip"):]), dev, "pio" in dev.lower()))
    return sorted(chips)


def map_pio_chips(servos):
    """Return {servo name: pwmchip number} for the pwm-pio outputs.

    An explicit "chip" in config.SERVOS wins. Otherwise the GPIO number is read from the
    device name if it has one, else the chips are matched in the order of the overlay
    lines (= the order of config.SERVOS). Check with: test_servos.py --find
    """
    pio = [(n, dev) for n, dev, is_pio in pwm_chips() if is_pio]
    by_gpio = {}
    for n, dev in pio:
        m = re.search(r"@(\d+)$", dev)
        if m:
            by_gpio[int(m.group(1))] = n
    result, free = {}, [n for n, _ in pio]
    gpios = {name: s["gpio"] for name, s in servos.items()}
    use_gpio_names = set(gpios.values()) <= set(by_gpio)
    for name, s in servos.items():
        if "chip" in s:
            result[name] = s["chip"]
        elif use_gpio_names:
            result[name] = by_gpio[s["gpio"]]
        elif free:
            result[name] = free.pop(0)
        else:
            raise RuntimeError("not enough pwm-pio outputs: check the dtoverlay=pwm-pio lines in "
                               "/boot/firmware/config.txt and reboot")
        if result[name] in free:
            free.remove(result[name])
    return result


class HardwarePwm:
    def __init__(self, chip):
        self.dir = PWM_ROOT / f"pwmchip{chip}"
        self.pwm = self.dir / "pwm0"
        if not self.pwm.exists():
            _write(self.dir / "export", 0)
        _write(self.pwm / "duty_cycle", 0)
        _write(self.pwm / "period", PERIOD_NS)
        self.enabled = False

    def set_us(self, us):
        _write(self.pwm / "duty_cycle", int(us * 1000))
        if not self.enabled:
            _write(self.pwm / "enable", 1)
            self.enabled = True

    def off(self):
        _write(self.pwm / "enable", 0)
        self.enabled = False


# ---------------------------------------------------------------- software PWM (lgpio)

_lgpio_handle = None


def _lgpio():
    global _lgpio_handle
    import lgpio
    if _lgpio_handle is None:
        for chip in (0, 4):                       # Pi 5 GPIO header is gpiochip0 (new kernels) or 4 (old)
            try:
                h = lgpio.gpiochip_open(chip)
            except lgpio.error:
                continue
            if "rp1" in lgpio.gpio_get_chip_info(h)[2].lower():
                _lgpio_handle = h
                break
            lgpio.gpiochip_close(h)
        else:
            raise RuntimeError("couldn't find the Pi 5 GPIO chip for lgpio")
    return lgpio, _lgpio_handle


class SoftwarePwm:
    def __init__(self, gpio):
        self.lg, self.h = _lgpio()
        self.gpio = gpio
        self.lg.gpio_claim_output(self.h, gpio, 0)

    def set_us(self, us):
        self.lg.tx_servo(self.h, self.gpio, int(us), 50)

    def off(self):
        self.lg.tx_servo(self.h, self.gpio, 0)


# ---------------------------------------------------------------- servos + motions

class Servos:
    def __init__(self, enabled=True, backend=None):
        self.cfg = config.SERVOS
        self.pos = {name: 0.0 for name in self.cfg}
        self.out = {}
        self.backend = "off"
        self.stop_event = threading.Event()
        self.thread = None
        if not enabled:
            print("[servos] off; motions are only printed")
            return
        backend = backend or config.SERVO_BACKEND
        try:
            if backend == "hardware":
                try:
                    chips = map_pio_chips(self.cfg)
                    self.out = {n: HardwarePwm(chips[n]) for n in self.cfg}
                    self.backend = "hardware"
                except Exception as e:
                    print(f"[servos] hardware PWM not available ({e}); using software PWM")
                    backend = "software"
            if backend == "software":
                self.out = {n: SoftwarePwm(s["gpio"]) for n, s in self.cfg.items()}
                self.backend = "software"
            print(f"[servos] {self.backend} PWM on " +
                  ", ".join(f"{n}=GPIO{s['gpio']}" for n, s in self.cfg.items()))
        except Exception as e:
            print(f"[servos] not available ({e}); motions are only printed")
            self.out = {}

    # --- single servo

    def to_us(self, name, p):
        """Position -100..100 -> pulse width in microseconds."""
        c = self.cfg[name]
        p = max(-100.0, min(100.0, float(p)))
        if c.get("invert"):
            p = -p
        span = (c["max_us"] - c["center_us"]) if p > 0 else (c["center_us"] - c["min_us"])
        return c["center_us"] + p / 100.0 * span

    def set(self, name, p):
        self.pos[name] = max(-100.0, min(100.0, float(p)))
        self.set_us(name, self.to_us(name, self.pos[name]))

    def set_us(self, name, us):
        """Send an exact pulse (used by calibration). Clamped to the datasheet range."""
        us = max(ABS_MIN_US, min(ABS_MAX_US, us))
        if name in self.out:
            self.out[name].set_us(us)

    # --- smooth moves

    def move(self, targets, seconds):
        """Glide to targets over `seconds`. Returns False if stopped."""
        start = dict(self.pos)
        steps = max(1, int(seconds / STEP_SECONDS))
        for i in range(1, steps + 1):
            if self.stop_event.is_set():
                return False
            t = 0.5 - 0.5 * math.cos(math.pi * i / steps)   # ease in and out
            for name, goal in targets.items():
                self.set(name, start[name] + (goal - start[name]) * t)
            time.sleep(STEP_SECONDS)
        return True

    def play(self, keyframes):
        for seconds, targets in keyframes:
            if not self.move(targets, seconds):
                return

    def motion_seconds(self, name):
        return sum(k[0] for k in config.MOTIONS[name])

    def run(self, name):
        """Start a motion in the background. Returns how long it takes."""
        if name not in config.MOTIONS:
            raise ValueError(f"no motion '{name}' in config.MOTIONS")
        self.stop()
        self.stop_event.clear()
        print(f"[servos] motion {name}")
        self.thread = threading.Thread(target=self.play, args=(config.MOTIONS[name],), daemon=True)
        self.thread.start()
        return self.motion_seconds(name)

    @property
    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def stop(self):
        """Freeze where the servos are now."""
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=1)
        self.thread = None

    def home(self):
        self.stop()
        self.stop_event.clear()
        self.play(config.MOTIONS["home"])

    def relax(self):
        """Stop sending pulses: the servos go limp."""
        for out in self.out.values():
            try:
                out.off()
            except Exception:
                pass

    def park(self):
        """Go home, then relax. Call when the program ends."""
        self.home()
        self.relax()

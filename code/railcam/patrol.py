#!/usr/bin/env python3
# Auto patrol: motor 10 s -> stop -> camera looks around -> repeat
import json, time, math, serial, lgpio

MOTOR_SPEED = 1100       # steps per second
MOVE_TIME = 10           # seconds of driving each cycle
DIRECTION = 1            # 1 forward, -1 backward

PIN_STEP, PIN_DIR, PIN_EN = 17, 27, 22
time.sleep(5)            # let the boards wake up after power on
ser = serial.Serial("/dev/ttyAMA0", 115200, timeout=1)
ser.reset_input_buffer()
h = lgpio.gpiochip_open(4)
for p in (PIN_STEP, PIN_DIR, PIN_EN):
    lgpio.gpio_claim_output(h, p, 0)

def send(cmd):
    ser.write((json.dumps(cmd) + "\n").encode()); time.sleep(0.01)

def cam(pan, tilt):
    send({"T": 133, "X": pan, "Y": 0, "SPD": 0, "ACC": 0})
    send({"T": 101, "joint": 1, "rad": round(math.radians(tilt), 4), "spd": 600, "acc": 20})

def drive(seconds):
    lgpio.gpio_write(h, PIN_EN, 0)
    lgpio.gpio_write(h, PIN_DIR, 1 if DIRECTION > 0 else 0)
    speed = 200.0
    end = time.time() + seconds
    while time.time() < end:
        if speed < MOTOR_SPEED: speed = min(MOTOR_SPEED, speed + 4000 / speed)
        half = 0.5 / speed
        lgpio.gpio_write(h, PIN_STEP, 1)
        t = time.perf_counter() + half
        while time.perf_counter() < t: pass
        lgpio.gpio_write(h, PIN_STEP, 0)
        t = time.perf_counter() + half
        while time.perf_counter() < t: pass

def look_around():
    lgpio.gpio_write(h, PIN_EN, 1)       # release motor so servos get full power
    for tilt in range(0, -81, -10):      # tilt 0 -> -80
        cam(0, tilt); time.sleep(0.3)
    cam(-90, -80); time.sleep(1.5)       # pan to -90
    for pan in range(-90, 91, 10):       # pan -90 -> 90
        cam(pan, -80); time.sleep(0.4)
    cam(0, 0); time.sleep(2)             # back to center

send({"T": 4, "cmd": 0})
cam(0, 0); time.sleep(2)
try:
    while True:
        print("motor moving", flush=True); drive(MOVE_TIME)
        print("looking around", flush=True); look_around()
finally:
    lgpio.gpio_write(h, PIN_EN, 1)
    lgpio.gpiochip_close(h)

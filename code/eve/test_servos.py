#!/usr/bin/env python3
"""Check and calibrate EVE's servos from the terminal.

    python test_servos.py --list                 PWM outputs and which servo uses which
    python test_servos.py --find                 wiggle each PWM output in turn: watch which servo moves
    python test_servos.py neck 0                 move one servo to a position (-100..100, 0 = center)
    python test_servos.py neck --us 1520         send an exact pulse width in microseconds
    python test_servos.py --calibrate right_arm  find min / center / max for one servo, step by step
    python test_servos.py --motion wave          play a motion from config.MOTIONS
    python test_servos.py --home                 all servos to center
    python test_servos.py --relax                stop the pulses: servos go limp
    add --software to any of these to use software PWM instead of the pwm-pio overlay

Servo names: right_arm, left_arm, neck (from config.SERVOS).
Stop EVE first if it runs on boot:  sudo systemctl stop eve
"""
import argparse
import sys
import time

import config
import servo

STEPS = {"+": 20, "-": -20, "++": 100, "--": -100}


def list_outputs():
    chips = servo.pwm_chips()
    if not chips:
        print("No PWM outputs found. Did setup_pi.sh run, and did you reboot?")
        return
    print("PWM outputs:")
    for n, dev, pio in chips:
        print(f"  pwmchip{n:<3} {'PIO  ' if pio else 'other'}  {dev}")
    try:
        mapping = servo.map_pio_chips(config.SERVOS)
        print("\nServo -> output (check it with --find):")
        for name, chip in mapping.items():
            print(f"  {name:<10} GPIO{config.SERVOS[name]['gpio']:<3} -> pwmchip{chip}")
    except RuntimeError as e:
        print(f"\n{e}")


def find():
    pio = [n for n, _, is_pio in servo.pwm_chips() if is_pio]
    if not pio:
        sys.exit("No pwm-pio outputs. Check /boot/firmware/config.txt and reboot.")
    for n in pio:
        print(f"pwmchip{n}: wiggling... which servo moves?")
        out = servo.HardwarePwm(n)
        for us in (1520, 1400, 1640, 1400, 1640, 1520):
            out.set_us(us)
            time.sleep(0.35)
        time.sleep(0.5)
    print("If the order is wrong, add \"chip\": N to that servo in config.SERVOS.")


def calibrate(servos, name):
    c = config.SERVOS[name]
    us = c["center_us"]
    found = {"min": c["min_us"], "center": c["center_us"], "max": c["max_us"]}
    print(f"Calibrating {name} (GPIO{c['gpio']}). Start at {us} us.")
    print("Type then Enter:  +  -  (20 us)   ++  --  (100 us)   a number = go to that us")
    print("                  min / center / max = save the current position   q = done")
    print("Go slowly near the ends: stop BEFORE the joint hits the body or the servo buzzes.")
    servos.set_us(name, us)
    while True:
        cmd = input(f"[{name} {us} us] > ").strip().lower()
        if cmd in STEPS:
            us += STEPS[cmd]
        elif cmd.isdigit():
            us = int(cmd)
        elif cmd in found:
            found[cmd] = us
            print(f"  {cmd} = {us}")
            continue
        elif cmd in ("q", "quit", "exit"):
            break
        elif cmd:
            print("  ?")
            continue
        us = max(servo.ABS_MIN_US, min(servo.ABS_MAX_US, us))
        servos.set_us(name, us)
    lo, hi = sorted((found["min"], found["max"]))
    print("\nPut this line in SERVOS in config.py (nano ~/eve/config.py):")
    print(f'    "{name}": {{"gpio": {c["gpio"]}, "min_us": {lo}, "center_us": {found["center"]}, '
          f'"max_us": {hi}, "invert": {c.get("invert", False)}}},')
    print("Then check the direction with --motion. If it moves the wrong way, flip \"invert\".")


def main():
    ap = argparse.ArgumentParser(description="Test and calibrate EVE's servos")
    ap.add_argument("name", nargs="?", choices=list(config.SERVOS))
    ap.add_argument("position", nargs="?", type=float, help="-100..100")
    ap.add_argument("--us", type=int, help="exact pulse width in microseconds")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--find", action="store_true")
    ap.add_argument("--calibrate", choices=list(config.SERVOS))
    ap.add_argument("--motion", choices=list(config.MOTIONS))
    ap.add_argument("--home", action="store_true")
    ap.add_argument("--relax", action="store_true")
    ap.add_argument("--software", action="store_true", help="use software PWM")
    args = ap.parse_args()

    if args.list:
        return list_outputs()
    if args.find:
        return find()

    servos = servo.Servos(backend="software" if args.software else None)
    if not servos.out:
        sys.exit("Servos not available (see the message above).")
    # Software pulses stop when this program ends; hardware pulses keep holding.
    hold = servos.backend == "software"

    if args.calibrate:
        calibrate(servos, args.calibrate)
    elif args.motion:
        seconds = servos.run(args.motion)
        time.sleep(seconds + 0.2)
    elif args.home:
        servos.home()
    elif args.relax:
        servos.relax()
        print("Relaxed.")
        return
    elif args.name and args.us is not None:
        servos.set_us(args.name, args.us)
        print(f"{args.name} -> {args.us} us")
    elif args.name and args.position is not None:
        servos.set(args.name, args.position)
        print(f"{args.name} -> {args.position:+.0f} ({servos.to_us(args.name, args.position):.0f} us)")
    else:
        ap.print_help()
        return
    if hold and not args.calibrate:
        print("Software PWM: holding for 3 s...")
        time.sleep(3)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except OSError as e:
        sys.exit(f"Error: {e}\nPermission problem? Log out and back in once after setup_pi.sh, or reboot.")

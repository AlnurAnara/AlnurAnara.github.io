# EVE on the Raspberry Pi 5: step by step

There are two places where you type commands. Every step tells you which one:

- **[PC]**: a terminal window on your own computer (Windows PowerShell, or Terminal on Mac)
- **[Pi]**: a terminal window that is connected to the Pi over SSH. You know you are on the Pi
  when the line starts with `pi5@`

Type (or paste) the grey commands one line at a time and press **Enter** after each one.
In PowerShell, **right-click pastes**. On the Pi, `Ctrl+C` stops a running program.

**Your Pi already runs and you can log in as `pi5@10.42.0.40`?** Then skip steps 1 and 3,
and do step 2 with the Pi switched off.

**You need:** Raspberry Pi 5, microSD card (32 GB or bigger), the official 27 W USB-C power
supply, an SD card reader for your PC, and Wi-Fi that both the PC and the Pi can join.

---

## Step 1. Put Raspberry Pi OS on the SD card   [PC, no terminal]

1. Download and install **Raspberry Pi Imager** from raspberrypi.com/software.
2. Put the SD card in your PC and open Imager.
3. **Choose Device** → *Raspberry Pi 5*.
   **Choose OS** → *Raspberry Pi OS (64-bit)*.
   **Choose Storage** → your SD card. Click **Next**.
4. It asks "Would you like to apply OS customisation settings?" → **Edit settings**.
   - **General** tab:
     - hostname: any name you like
     - username: `pi5`, and a password you will remember
     - Configure wireless LAN: your Wi-Fi name and password, Wireless LAN country: `KZ`
     - Locale: time zone `Asia/Almaty`
   - **Services** tab: tick **Enable SSH** → *Use password authentication*.
   - **Save**, then **Yes**, then **Yes** to erase the card.
5. Wait until Imager says it's finished, then take the card out.

> Your Pi's login is `pi5@10.42.0.40` (username `pi5`, address `10.42.0.40`). Every command in this
> guide uses that. If the address ever changes, put the new one wherever you see `10.42.0.40`.

## Step 2. Wire the speaker amp, the mic and the servos   [no terminal, Pi unplugged]

**MAX98357A amplifier → Pi 5 header**

| MAX98357A | Pi 5 pin | |
|---|---|---|
| VIN | pin 2 (5 V) | not 3.3 V |
| GND | pin 6 (GND) | |
| BCLK | pin 12 (GPIO18) | |
| LRC | pin 35 (GPIO19) | |
| DIN | pin 40 (GPIO21) | |
| SD | nothing | mono |
| GAIN | nothing | 9 dB; if too loud/distorted later, wire GAIN to VIN |

- **Speaker (4 Ω 3 W)** → the two screw terminals on the amp (+ and −). Never to GND.
- **USB mic** → any USB port on the Pi.
- The INMP441 stays unwired for now.

**Servos: 3 × AGFRC B13DLM V2** (black / white / red wires)

| Servo | White (signal) → Pi | Red (+) | Black (−) |
|---|---|---|---|
| right arm | pin 32 (GPIO12) | servo supply + | servo supply − |
| left arm | pin 33 (GPIO13) | servo supply + | servo supply − |
| neck | pin 31 (GPIO6) | servo supply + | servo supply − |

- **Black** = ground (−), **red** = power (+), **white** = signal.
- **Power the servos from their own 5–6 V supply** (for example a 5 V or 6 V BEC/step-down from
  your DC jack, **3 A or more**). The servos accept 4.8–8.4 V, but 5–6 V is gentler on them.
  **Never from the Pi's 5 V pin**: three servos starting at once can make the Pi crash or reboot.
- **Join the grounds:** connect the servo supply's − to a Pi GND pin (pin 30 or 34).
  Without this the servos won't understand the signal.
- A 470–1000 µF capacitor across the servo supply (+ to +, − to −) stops voltage dips
  when they move.
- Before mounting a servo in the arm/neck, let it find its center first (step 11), then attach
  the horn/arm in the middle position.

Check every wire against a pinout picture (search "Raspberry Pi 5 pinout", or run `pinout`
on the Pi later) before powering on. A wire one pin off can damage the Pi.

## Step 3. First start   [no terminal]

Put the SD card in the Pi, plug in the power, and wait **2–3 minutes**
(the first boot is slow; it joins your Wi-Fi by itself).

## Step 4. Connect to the Pi   [PC → becomes Pi]

1. Open a terminal on your PC:
   - **Windows:** press the Windows key, type `PowerShell`, open **Windows PowerShell**.
   - **Mac:** press Cmd+Space, type `Terminal`, press Enter.
2. Type:
   ```
   ssh pi5@10.42.0.40
   ```
3. The first time it asks `Are you sure you want to continue connecting?` → type `yes`, Enter.
4. Type the password from step 1. **Nothing appears while you type, that's normal.** Press Enter.
5. The line now starts with `pi5@`. This window is now your **Pi window**. Keep it open.

If it says `Connection timed out`: check the Pi is on and the PC is connected to the same network
as before (a `10.42.0.x` address usually means the Pi gets its connection through your PC's
shared network or hotspot, so that sharing must be turned on). Wait a minute and try again.

## Step 5. Update the Pi   [Pi]

```
sudo apt update && sudo apt full-upgrade -y
sudo reboot
```
The connection closes. Wait 1 minute, then in the same window connect again:
```
ssh pi5@10.42.0.40
```

## Step 6. Copy the EVE files to the Pi   [PC]

1. On your PC, right-click `eve.zip` → **Extract All** (Mac: double-click it).
   Find the folder that contains `setup_pi.sh`, `config.py` and the other files: that is your
   `eve` folder. (Windows often makes `eve\eve`; you want the inner one.)
2. Open a **second** PowerShell/Terminal window. This one stays on your **PC**.
3. Go to the folder that **contains** the `eve` folder. If it's in Downloads:
   - Windows: `cd $HOME\Downloads\eve`  (the outer folder, if you have `eve\eve`)
   - Mac: `cd ~/Downloads`
4. Copy it:
   ```
   scp -r eve pi5@10.42.0.40:~/
   ```
   Type the Pi password when asked.
5. Check in the **Pi window**:
   ```
   ls ~/eve
   ```
   You should see `config.py  eve_assistant.py  news.py  README.md  robot.py  servo.py  setup_pi.sh  test_servos.py  test_voice.py  voice.py`.

## Step 7. Install everything (AI model, Whisper, Piper, voices, servo outputs)   [Pi]

```
cd ~/eve
bash setup_pi.sh
```
- It asks for the Pi password once (for `sudo`).
- It takes **15–30 minutes**: it compiles Whisper.cpp and downloads the AI model (~1 GB).
  Keep the PC awake and the window open.
- `WARNING: No NVIDIA/AMD GPU detected` from Ollama is normal: it runs on the Pi's CPU.
- At the end you get a list. Every line should say **OK**.
- If the connection breaks halfway, connect again (step 4), `cd ~/eve`, and run
  `bash setup_pi.sh` again: finished parts are skipped.
- If it says `$'\r': command not found`, run `sed -i 's/\r$//' setup_pi.sh` and try again.

Then restart so the sound card turns on:
```
sudo reboot
```
Wait 1 minute and connect again: `ssh pi5@10.42.0.40`

## Step 8. Find the speaker and mic names   [Pi]

```
aplay -l
```
Look for a line like `card 2: sndrpigooglevoi [...]`. That's the speaker amp.
```
arecord -l
```
Look for your USB mic, for example `card 3: Device [USB PnP Sound Device]`. The name is the
word right after the number: here `Device`.

If your names are different from `sndrpigooglevoi` and `Device`, edit the config:
```
nano ~/eve/config.py
```
Use the arrow keys to find these lines and change the name after `CARD=`:
```
MIC_DEVICE = "plughw:CARD=Device,DEV=0"
SPEAKER_DEVICE = "plughw:CARD=sndrpigooglevoi,DEV=0"
```
Save: **Ctrl+O**, Enter. Exit: **Ctrl+X**.

## Step 9. Test the speaker, the mic and the voice   [Pi]

```
cd ~/eve
```
**Speaker** (you should hear a voice say "Front left", "Front right"):
```
.venv/bin/python test_voice.py --speaker
```
**Mic** (talk for 4 seconds, then you hear yourself back):
```
.venv/bin/python test_voice.py --mic
```
If it says *Very quiet*: run `alsamixer`, press **F6**, choose the USB mic, raise **Capture**
with the up arrow, exit with **Esc**.

**EVE's voice**:
```
.venv/bin/python test_voice.py
.venv/bin/python test_voice.py "Hello, I am EVE. Nice to meet you."
```
The first time takes a few seconds longer, while Piper loads.

## Step 10. Choose and change the voice   [Pi]

Listen to the robot levels (plain, mild, medium, strong):
```
.venv/bin/python test_voice.py --compare levels
```
Listen to all 4 voices:
```
.venv/bin/python test_voice.py --compare voices
```
Try one combination:
```
.venv/bin/python test_voice.py --voice en_US-hfc_female-medium --level strong
.venv/bin/python test_voice.py --no-chirp
```
When you like one, save it in the config:
```
nano ~/eve/config.py
```
Change these lines in the *Voice* section, then **Ctrl+O**, Enter, **Ctrl+X**:

| Line | What it does |
|---|---|
| `PIPER_VOICE = "en_US-amy-medium"` | which voice |
| `VOICE_LEVEL = "medium"` | `plain`, `mild`, `medium`, `strong` |
| `VOICE_SPEED = 1.08` | 1.0 normal, bigger = slower |
| `VOICE_NOISE = 0.35` | smaller = flatter, more robotic |
| `VOICE_CHIRP = True` | beep before talking: `True` / `False` |
| `VOICE_VOLUME = 0.8` | 0.1 – 1.0 |

Run `.venv/bin/python test_voice.py` again to hear the result.

To fine-tune the robot sound, edit the numbers in `VOICE_EFFECTS` in the same file:
- `pitch 500`: bigger = higher, smaller voice
- `echo 0.8 0.7 6 0.45`: the metallic sound; keep the third number between 4 and 9
- `tremolo 45 18`: digital flutter; if words get hard to understand, make the second number smaller

## Step 11. Test and calibrate the servos   [Pi]

```
cd ~/eve
```
**1. Check the Pi made the 3 PWM outputs** (setup added them; needs the reboot after setup):
```
.venv/bin/python test_servos.py --list
```
You should see 3 lines marked `PIO`, and `right_arm`, `left_arm`, `neck` each with a pwmchip.

**2. Check each output drives the right servo** (do this before the horns/arms are attached):
```
.venv/bin/python test_servos.py --find
```
Each output wiggles in turn, in the order right arm → left arm → neck. If they come in a
different order, add `"chip": N` (the number it printed) to that servo in `config.py`.

**3. Center all servos**, then attach the horns/arms in the middle position:
```
.venv/bin/python test_servos.py --home
```

**4. Find each joint's safe limits** (one servo at a time):
```
.venv/bin/python test_servos.py --calibrate right_arm
```
Type `+` or `-` and Enter to move 20 µs, `++` / `--` for 100 µs.
Move slowly towards one end. **Stop before the arm touches the body** (or the servo starts
buzzing), type `min` (or `max` for the other end). Go back to the middle and type `center`,
then `q`. It prints a line: copy it into `SERVOS` in `config.py` (`nano ~/eve/config.py`).
Repeat for `left_arm` and `neck`.

**5. Try the motions:**
```
.venv/bin/python test_servos.py --motion wave
.venv/bin/python test_servos.py --motion raise_arms
.venv/bin/python test_servos.py --motion look_left
```
If a servo goes the wrong way (left arm goes down on "raise", head looks right on "look left"),
change its `"invert"` to the other value (`True` ↔ `False`) in `config.py`.
Speeds and angles of each motion are in `MOTIONS` in `config.py`.

Other useful commands:
```
.venv/bin/python test_servos.py neck 30          # move to position 30 (-100..100)
.venv/bin/python test_servos.py --relax          # stop pulses, servos go limp
.venv/bin/python test_servos.py --motion wave --software   # if the PIO outputs don't work
```

**Voice commands** (Step 12): "wave", "raise your arms", "look left", "look right",
"go home", and "stop" (freezes the servos at once). Only short sentences count, so
"what is a wave?" still goes to the AI. At most 8 motions per minute, so they don't overheat.

## Step 12. Run EVE   [Pi]

Go one level at a time. Stop each one with **Ctrl+C**.
```
cd ~/eve
```
1. AI only, type questions, answers printed:
   ```
   .venv/bin/python eve_assistant.py --keyboard --no-serial --no-voice
   ```
2. AI + voice:
   ```
   .venv/bin/python eve_assistant.py --keyboard --no-serial
   ```
3. Mic + AI + voice (press Enter, then speak):
   ```
   .venv/bin/python eve_assistant.py --trigger enter --no-serial
   ```
4. Full robot, with the eyes (ESP32) and the servos (touch the base to talk):
   ```
   .venv/bin/python eve_assistant.py
   ```

## Step 13. Start EVE automatically on power-up   [Pi, optional, do it last]

```
sudo nano /etc/systemd/system/eve.service
```
Paste this (right-click in PowerShell), then **Ctrl+O**, Enter, **Ctrl+X**:
```
[Unit]
Description=EVE voice assistant
After=ollama.service sound.target
Wants=ollama.service

[Service]
User=pi5
WorkingDirectory=/home/pi5/eve
ExecStart=/home/pi5/eve/.venv/bin/python eve_assistant.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
```
Turn it on:
```
sudo systemctl enable --now eve
```
Useful commands:
```
journalctl -u eve -f          # watch what EVE prints (Ctrl+C to stop watching)
sudo systemctl stop eve       # stop EVE (do this before running test_voice.py)
sudo systemctl disable eve    # stop auto-start
```

## Step 14. Turn the Pi off safely   [Pi]

```
sudo shutdown now
```
Wait until the green light stops blinking, then unplug the power.
Pulling the plug while it runs can damage the SD card.

---

## Every day after that

1. Power on the Pi, wait 1 minute.
2. **[PC]** `ssh pi5@10.42.0.40`
3. **[Pi]** `cd ~/eve` then `.venv/bin/python eve_assistant.py` (skip if auto-start is on)

## Sending a changed file from the PC to the Pi   [PC]

From the folder that contains `eve`:
```
scp eve/config.py pi5@10.42.0.40:~/eve/
```
(Or just edit it on the Pi with `nano`.)

## If something goes wrong

| What you see | Where | Fix |
|---|---|---|
| `Connection timed out` on ssh | PC | Pi still booting, or the PC's shared network/hotspot is off |
| `Permission denied` on ssh | PC | wrong password or username from step 1 |
| `aplay -l` has no `sndrpigooglevoi` | Pi | `tail /boot/firmware/config.txt` must show `dtoverlay=googlevoicehat-soundcard`; then `sudo reboot` |
| `--speaker` silent | — | recheck wires: BCLK pin 12, LRC pin 35, DIN pin 40, VIN 5 V |
| crackling, distorted | Pi | lower `VOICE_VOLUME`, or wire GAIN to VIN |
| `aplay failed ... busy` | Pi | EVE is already running: `sudo systemctl stop eve` |
| `piper failed` | Pi | `cd ~/eve && bash setup_pi.sh` again |
| `Can't reach Ollama` | Pi | `sudo systemctl restart ollama` |
| servos don't move at all | Pi | check the grounds are joined, the servo supply is on, then `test_servos.py --list` |
| `--list` shows no `PIO` outputs | Pi | `tail /boot/firmware/config.txt` must show 3 `dtoverlay=pwm-pio` lines; `sudo apt full-upgrade`, reboot; or use `--software` |
| `Permission denied` on servos | Pi | log out and in again once after setup (or reboot) |
| servo buzzes when still | Pi | it is pushing against a stop: make that end's `min_us`/`max_us` 50 µs smaller |
| Pi reboots when servos move | — | servos are on the Pi's 5 V: give them their own supply |
| servos jitter (software PWM) | Pi | get the PIO outputs working (rows above) |
| words unclear | Pi | `--level mild`, or smaller tremolo/echo numbers |
| answers too slow | Pi | smaller `MAX_ANSWER_TOKENS` in config.py |

#!/usr/bin/env bash
# EVE setup for Raspberry Pi 5 (Raspberry Pi OS Bookworm, 64-bit).
# Installs: system packages, sound card + eyes UART + servo PWM settings, Ollama + the LLM,
# Whisper.cpp + speech model, Piper + voices, the Python environment.
# Run it from the eve folder:   bash setup_pi.sh
# Safe to run again: finished steps are skipped.
set -euo pipefail

EVE_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$EVE_DIR"
BOOT=/boot/firmware/config.txt
VOICES="$HOME/piper-voices"
HF=https://huggingface.co/rhasspy/piper-voices/resolve/main
LLM=$(python3 -c "import config; print(config.OLLAMA_MODEL)")
SERVO_GPIOS=$(python3 -c "import config; print(' '.join(str(s['gpio']) for s in config.SERVOS.values()))")

step() { echo; echo "=================== $* ==================="; }

step "1/7 System packages"
sudo apt update
sudo apt install -y git build-essential cmake curl sox alsa-utils \
    python3-venv python3-dev python3-gpiozero python3-lgpio

step "2/7 Sound card (MAX98357A), eyes UART, servo PWM"
[ -f "$BOOT.before-eve" ] || sudo cp "$BOOT" "$BOOT.before-eve"
if ! grep -q "EVE robot" "$BOOT"; then
    sudo tee -a "$BOOT" >/dev/null <<'EOF2'

[all]
# --- EVE robot ---
dtoverlay=googlevoicehat-soundcard
dtparam=uart0=on
EOF2
fi
sudo sed -i '/^dtoverlay=uart2-pi5$/d' "$BOOT"          # old Maestro port, not used any more
if ! grep -q "EVE servos" "$BOOT"; then
    {
        echo
        echo "[all]"
        echo "# --- EVE servos: one PIO PWM output per servo GPIO ---"
        for g in $SERVO_GPIOS; do echo "dtoverlay=pwm-pio,gpio=$g"; done
    } | sudo tee -a "$BOOT" >/dev/null
fi
echo "Boot settings (backup: $BOOT.before-eve):"
grep -E "googlevoicehat|uart0|pwm-pio" "$BOOT" | sed 's/^/    /'

# Let the gpio group (your user) control the PWM outputs without sudo
sudo tee /etc/udev/rules.d/99-eve-pwm.rules >/dev/null <<'EOF2'
SUBSYSTEM=="pwm*", PROGRAM="/bin/sh -c 'chgrp -R gpio /sys%p && chmod -R g=u /sys%p'"
EOF2
sudo udevadm control --reload-rules || true

sudo raspi-config nonint do_serial_cons 1 || true   # free /dev/ttyAMA0 from the login console
sudo usermod -aG dialout,gpio,audio "$USER"

step "3/7 Ollama + $LLM"
if ! command -v ollama >/dev/null; then
    curl -fsSL https://ollama.com/install.sh | sh
fi
sudo systemctl enable --now ollama
sleep 2
ollama pull "$LLM"

step "4/7 Whisper.cpp (speech to text)"
if [ ! -d "$HOME/whisper.cpp" ]; then
    git clone --depth 1 https://github.com/ggml-org/whisper.cpp "$HOME/whisper.cpp"
fi
(
    cd "$HOME/whisper.cpp"
    [ -x build/bin/whisper-cli ] || { cmake -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j4 --config Release; }
    [ -f models/ggml-base.en.bin ] || bash ./models/download-ggml-model.sh base.en
)

step "5/7 Python environment (Piper, serial)"
[ -d .venv ] || python3 -m venv --system-site-packages .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install piper-tts pyserial

step "6/7 Piper voices"
mkdir -p "$VOICES"
get_voice() {   # $1 = folder on Hugging Face, $2 = voice name
    for ext in onnx onnx.json; do
        f="$VOICES/$2.$ext"
        if [ ! -s "$f" ]; then
            echo "Downloading $2.$ext"
            curl -fL --retry 3 -o "$f.part" "$HF/$1/$2.$ext?download=true" && mv "$f.part" "$f"
        fi
    done
}
get_voice en/en_US/amy/medium        en_US-amy-medium
get_voice en/en_US/hfc_female/medium en_US-hfc_female-medium
get_voice en/en_US/kristin/medium    en_US-kristin-medium
get_voice en/en_US/lessac/medium     en_US-lessac-medium

step "7/7 Quick check"
.venv/bin/python - <<'EOF'
import config, voice
from pathlib import Path
ok = lambda c: "OK     " if c else "MISSING"
print(ok(Path(config.WHISPER_BIN).exists()), "whisper-cli")
print(ok(Path(config.WHISPER_MODEL).exists()), "whisper model")
print(ok(bool(voice.list_voices())), "piper voices:", ", ".join(voice.list_voices()))
EOF
ollama list | grep -q "${LLM%%:*}" && echo "OK      $LLM" || echo "MISSING $LLM"
.venv/bin/python -m piper --help >/dev/null 2>&1 && echo "OK      piper" || echo "MISSING piper"

echo
echo "Done. Now reboot so the sound card and serial ports appear:   sudo reboot"
echo "After the reboot:  aplay -l   and   arecord -l   (check the names in config.py)"
echo "Then test the voice:   .venv/bin/python test_voice.py"
echo "And the servos:        .venv/bin/python test_servos.py --list"

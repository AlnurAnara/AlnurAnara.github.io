"""EVE's voice: text to speech -> sox robot effect -> speaker.

Text to speech engine (TTS_ENGINE in config.py):
    "windows"  the voice built into Windows (no install, used on the laptop)
    "piper"    Piper neural voices (used on the Pi)
    "auto"     Windows voice on Windows, Piper everywhere else

Used by eve_assistant.py and test_voice.py. All settings are in config.py.
"""
import base64
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import config

TMP = Path(tempfile.gettempdir()) / "eve"
TMP.mkdir(exist_ok=True)


def _sox():
    """Find sox: on the PATH (Pi, Ubuntu, or Windows after `winget install ChrisBagwell.SoX`)."""
    found = shutil.which("sox")
    if found:
        return found
    if sys.platform == "win32":
        links = Path.home() / "AppData/Local/Microsoft/WinGet/Links/sox.exe"
        if links.exists():
            return str(links)
        for p in (Path.home() / "AppData/Local/Microsoft/WinGet/Packages").glob("ChrisBagwell.SoX*/sox-*/sox.exe"):
            return str(p)
    return "sox"


def voice_path(voice=None):
    """Turn a voice name like 'en_US-amy-medium' into the .onnx path."""
    p = Path(voice or config.PIPER_VOICE)
    if p.suffix != ".onnx":
        p = Path(config.VOICES_DIR) / f"{p.name}.onnx"
    if not p.exists():
        raise FileNotFoundError(f"voice not found: {p} (run setup_pi.sh, or check PIPER_VOICE)")
    return p


def list_voices():
    return sorted(p.stem for p in Path(config.VOICES_DIR).glob("*.onnx"))


def _piper(text, model, out):
    cmd = [sys.executable, "-m", "piper", "-m", str(model), "-f", str(out),
           "--length-scale", str(config.VOICE_SPEED),
           "--noise-scale", str(config.VOICE_NOISE)]
    # Make Piper read the text as UTF-8. Without this, Windows uses its own code page
    # and text with curly quotes or dashes (news headlines) crashes Piper.
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    r = subprocess.run(cmd, input=text, text=True, encoding="utf-8", capture_output=True, env=env)
    if r.returncode != 0:
        errors = [l for l in r.stderr.splitlines() if "Error" in l]
        raise RuntimeError(f"piper failed: {' | '.join(errors[:2]) or r.stderr.strip()[-400:]}")


_WINDOWS_TTS = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Name -like "*$env:EVE_VOICE*" } | Select-Object -First 1
if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }
$s.Rate = [int]$env:EVE_RATE
$s.SetOutputToWaveFile($env:EVE_OUT)
$s.Speak($env:EVE_TEXT)
$s.Dispose()
"""


def engine():
    e = getattr(config, "TTS_ENGINE", "auto")
    if e == "auto":
        return "windows" if sys.platform == "win32" else "piper"
    return e


def _windows_tts(text, out, voice=None):
    """Speak into a wav file with the voice that comes with Windows (no install)."""
    env = dict(os.environ, EVE_TEXT=text, EVE_OUT=str(out),
               EVE_VOICE=voice or getattr(config, "WINDOWS_VOICE", "Zira"),
               EVE_RATE=str(getattr(config, "WINDOWS_VOICE_RATE", -1)))
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                        base64.b64encode(_WINDOWS_TTS.encode("utf-16-le")).decode()],
                       env=env, capture_output=True)   # bytes: Windows messages use its own code page
    if r.returncode != 0 or not Path(out).exists():
        err = r.stderr.decode("oem" if sys.platform == "win32" else "utf-8", errors="replace")
        raise RuntimeError(f"Windows voice failed: {err.strip()[-300:]}")


def _chirp(rate):
    """A short rising beep at the same sample rate as the voice, so sox can join them."""
    beep = TMP / "chirp.wav"
    subprocess.run([_sox(), "-n", "-r", str(rate), "-c", "1", "-b", "16", str(beep),
                    "synth", "0.12", "sine", "1400-2600", "fade", "0", "0.12", "0.04",
                    "gain", "-12", "pad", "0", "0.05"],
                   check=True, capture_output=True)
    return beep


# Robot filter that runs after sox, for levels listed in config.VOICE_ROBOT.
# ring_hz/ring_mix: ring modulation (multiplies the voice by a tone = metallic robot sound)
# crush: keep every Nth sample (lower sample rate = digital, grainy)   bits: fewer = harsher
# metal_ms/metal: short echo with feedback = hollow "tin can" resonance
ROBOT_DEFAULTS = {
    "eve": {"ring_hz": 90, "ring_mix": 0.55, "crush": 3, "bits": 9, "metal_ms": 3.5, "metal": 0.55},
}


def _robotize(wav_in, wav_out, fx):
    import numpy as np
    with wave.open(str(wav_in)) as w:
        rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    t = np.arange(len(x)) / rate

    mix = fx.get("ring_mix", 0)
    if mix:
        x = x * ((1 - mix) + mix * np.sin(2 * np.pi * fx.get("ring_hz", 80) * t))

    d = int(rate * fx.get("metal_ms", 0) / 1000)
    fb = fx.get("metal", 0)
    if d > 0 and fb:
        y = x.copy()
        for i in range(d, len(y), d):            # feedback comb filter, block by block
            y[i:i + d] += fb * y[i - d:i - d + len(y[i:i + d])]
        x = y

    n = int(fx.get("crush", 1))
    if n > 1:
        x = np.repeat(x[::n], n)[:len(x)]
    bits = fx.get("bits", 16)
    if bits < 16:
        q = 2 ** (bits - 1)
        x = np.round(x * q) / q

    peak = float(np.max(np.abs(x))) or 1.0
    x = x / peak * 0.9 * config.VOICE_VOLUME
    with wave.open(str(wav_out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((x * 32767).astype(np.int16).tobytes())
    return Path(wav_out)


def robot_fx(level):
    return {**ROBOT_DEFAULTS, **getattr(config, "VOICE_ROBOT", {})}.get(level)


def synthesize(text, voice=None, level=None, chirp=None, out=None):
    """Make a wav file of EVE saying `text`. Returns its path."""
    raw = TMP / "tts_raw.wav"
    out = Path(out) if out else TMP / "tts.wav"
    if raw.exists():
        raw.unlink()
    if engine() == "windows":
        _windows_tts(text, raw, voice)
    else:
        _piper(text, voice_path(voice), raw)

    level = level or config.VOICE_LEVEL
    if level not in config.VOICE_EFFECTS:
        raise ValueError(f"unknown VOICE_LEVEL '{level}', use one of {list(config.VOICE_EFFECTS)}")
    effect = config.VOICE_EFFECTS[level].split()
    chirp = config.VOICE_CHIRP if chirp is None else chirp

    try:
        inputs = [str(raw)]
        if chirp:
            with wave.open(str(raw)) as w:
                inputs.insert(0, str(_chirp(w.getframerate())))
        subprocess.run([_sox(), *inputs, str(out), *effect,
                        "gain", "-n", "-1", "vol", str(config.VOICE_VOLUME)],
                       check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError) as e:
        err = getattr(e, "stderr", b"") or b""
        print(f"[voice] sox effect failed, using the plain voice: {e} {err.decode(errors='ignore')[-200:]}")
        out = raw

    fx = robot_fx(level)
    if fx:
        try:
            return _robotize(out, TMP / "tts_robot.wav", fx)
        except Exception as e:
            print(f"[voice] robot filter failed, skipping it: {e}")
    return out


def play(wav):
    """Play a wav: the Pi speaker, or the laptop speakers when there is no Pi."""
    if sys.platform == "win32":
        import winsound
        winsound.PlaySound(str(wav), winsound.SND_FILENAME)
        return
    r = subprocess.run(["aplay", "-q", "-D", config.SPEAKER_DEVICE, str(wav)],
                       capture_output=True, text=True)
    if r.returncode == 0:
        return
    # Not on the Pi (e.g. an Ubuntu laptop): try the computer's default speakers.
    for cmd in (["paplay", str(wav)], ["aplay", "-q", str(wav)]):
        if shutil.which(cmd[0]) and subprocess.run(cmd, capture_output=True).returncode == 0:
            return
    raise RuntimeError(f"aplay failed on {config.SPEAKER_DEVICE}: {r.stderr.strip()} "
                       "(check SPEAKER_DEVICE in config.py against `aplay -l`)")


def say(text, **kw):
    play(synthesize(text, **kw))

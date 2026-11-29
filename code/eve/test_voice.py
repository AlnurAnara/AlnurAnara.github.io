#!/usr/bin/env python3
"""Check EVE's speaker, mic and voice from the terminal.

    python test_voice.py                       say a test sentence with the config.py voice
    python test_voice.py "Hello, I am EVE"     say your own text
    python test_voice.py --level strong        try another effect: plain, mild, medium, strong
    python test_voice.py --voice en_US-hfc_female-medium
    python test_voice.py --compare levels      same voice, every effect level in turn
    python test_voice.py --compare voices      every installed voice, same effect level
    python test_voice.py --no-chirp            without the beep
    python test_voice.py --save eve.wav        also keep the sound file
    python test_voice.py --speaker             plain test tone (checks wiring, no Piper)
    python test_voice.py --mic                 record 4 s from the mic and play it back

When you like a voice, copy its name/level into PIPER_VOICE / VOICE_LEVEL in config.py.
"""
import argparse
import array
import math
import shutil
import subprocess
import sys
import time
import wave

import config
import mic
import voice

DEFAULT_TEXT = "Hi, I'm EVE. Directive: protect the planet. Do you want to hear some ecology news?"


def speaker_test():
    if sys.platform == "win32":
        print("Test sound on the Windows speaker")
        import winsound
        winsound.MessageBeep()
        return
    print(f"Test tone on {config.SPEAKER_DEVICE} (Ctrl+C to stop early)")
    subprocess.run(["speaker-test", "-D", config.SPEAKER_DEVICE, "-c", "2", "-t", "wav", "-l", "1"])


def mic_test(seconds=4):
    wav = voice.TMP / "mic_test.wav"
    print(f"Recording {seconds} s from {mic.describe()}... talk now!")
    try:
        data = mic.record_seconds(seconds)
    except Exception as e:
        sys.exit(f"Recording failed ({e}). Run `python mic.py` to check the mic.")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(config.SAMPLE_RATE)
        w.writeframes(data)
    samples = array.array("h", data[: len(data) // 2 * 2])
    if samples:
        peak = max(abs(s) for s in samples)
        level = math.sqrt(sum(s * s for s in samples) / len(samples))
        print(f"Peak {peak} / 32767, average loudness {level:.0f}")
        if peak < 2000:
            print("Very quiet: talk closer, or raise the mic gain "
                  "(Pi: `alsamixer`, Windows: Settings > System > Sound > Input).")
    print("Playing it back...")
    voice.play(wav)


def say(text, args, label=None, **kw):
    if label:
        print(f"-> {label}")
    t0 = time.monotonic()
    wav = voice.synthesize(text, chirp=not args.no_chirp, **kw)
    print(f"   made in {time.monotonic() - t0:.1f} s")
    voice.play(wav)
    return wav


def main():
    ap = argparse.ArgumentParser(description="Test EVE's voice, speaker and mic")
    ap.add_argument("text", nargs="?", default=DEFAULT_TEXT)
    ap.add_argument("--voice", help=f"voice name (default {config.PIPER_VOICE})")
    ap.add_argument("--level", choices=list(config.VOICE_EFFECTS),
                    help=f"effect level (default {config.VOICE_LEVEL})")
    ap.add_argument("--compare", choices=["levels", "voices"])
    ap.add_argument("--no-chirp", action="store_true")
    ap.add_argument("--save", metavar="FILE", help="copy the result to this wav file")
    ap.add_argument("--speaker", action="store_true", help="test tone only")
    ap.add_argument("--mic", action="store_true", help="record and play back")
    args = ap.parse_args()

    if args.speaker:
        return speaker_test()
    if args.mic:
        return mic_test()

    if args.compare == "levels":
        for level in config.VOICE_EFFECTS:
            say(args.text, args, f"level {level}", voice=args.voice, level=level)
            time.sleep(0.7)
        return
    if args.compare == "voices":
        names = voice.list_voices()
        if not names:
            sys.exit(f"No voices in {config.VOICES_DIR}. Run setup_pi.sh first.")
        for name in names:
            say(args.text, args, name, voice=name, level=args.level)
            time.sleep(0.7)
        return

    print(f"Voice {args.voice or config.PIPER_VOICE}, effect {args.level or config.VOICE_LEVEL}")
    wav = say(args.text, args, voice=args.voice, level=args.level)
    if args.save:
        shutil.copy(wav, args.save)
        print(f"Saved {args.save}")


if __name__ == "__main__":
    try:
        main()
    except (FileNotFoundError, RuntimeError, ValueError) as e:
        sys.exit(f"Error: {e}")
    except KeyboardInterrupt:
        pass

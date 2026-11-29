#!/usr/bin/env python3
"""EVE voice assistant for the Raspberry Pi 5.

    USB mic -> Whisper.cpp -> text
        robot command?  -> command parser -> safety checks -> servos (Pi 5 pins)
        ecology news?   -> trusted RSS feeds (needs internet) -> voice -> speaker
        anything else   -> EVE's own knowledge first (knowledge.py, knowledge.txt)
                           -> local AI on the Pi (Ollama), if USE_LOCAL_MODEL
                           -> only if she still doesn't know: ChatGPT or Gemini
                              over Wi-Fi (llm.py), and she saves that answer
                              to learned.txt for next time -> voice -> speaker

Choose the AI with LLM_PROVIDER in config.py and put its key in api_keys.py.

The voice (Piper + robot effect) lives in voice.py; test it with test_voice.py.

The ESP32-C6 eye display gets one line per state over UART:
    IDLE     normal eyes, blinking
    LISTEN   big eyes while recording
    THINK    three dots while Whisper and the LLM work
    UNKNOWN  question mark when EVE didn't hear or doesn't know
    TALK     happy eyes while speaking

Run:
    python eve_assistant.py                  # touch sensor starts listening
    python eve_assistant.py --trigger enter  # press Enter instead
    python eve_assistant.py --trigger voice  # always listening
    python eve_assistant.py --keyboard --no-serial   # type questions, no eyes, no servos

On Windows the mic works without arecord (see mic.py) and the default trigger is Enter:
    python eve_assistant.py --no-serial      # press Enter, speak, EVE answers out loud
"""
import argparse
import collections
import re
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import config
import llm
import mic
import voice
from knowledge import Knowledge
from news import EcologyNews, is_more_request, is_news_request
from robot import RobotController
from servo import Servos

CHUNK_SECONDS = 0.03
TMP = Path(tempfile.gettempdir()) / "eve"
TMP.mkdir(exist_ok=True)

# Things Whisper "hears" in silence or noise
WHISPER_JUNK = {"", "you", "thank you", "thanks for watching"}


# ---------------------------------------------------------------- eyes

class Eyes:
    def __init__(self, port, baud, enabled=True):
        self.ser = None
        if enabled:
            try:
                import serial
                self.ser = serial.Serial(port, baud, timeout=0)
            except Exception as e:
                print(f"[eyes] not connected ({e}); states are only printed")

    def show(self, state):
        print(f"[eyes] {state}")
        if self.ser:
            self.ser.write((state + "\n").encode())


# ---------------------------------------------------------------- audio in

rms = mic.rms


def measure_threshold():
    """Listen to the room for one second and set the speech threshold above it."""
    print(f"[mic] {mic.backend()}: {mic.describe()}")
    data = mic.record_seconds(1)
    if not data:
        raise RuntimeError("The mic gave no audio. Test it with: python mic.py")
    step = int(config.SAMPLE_RATE * CHUNK_SECONDS) * 2
    levels = [rms(data[i:i + step]) for i in range(0, len(data) - step, step)]
    noise = sum(levels) / len(levels) if levels else 0.0
    threshold = max(config.MIN_THRESHOLD, noise * config.THRESHOLD_FACTOR)
    print(f"[mic] room noise {noise:.0f}, speech threshold {threshold:.0f}")
    return threshold


def record(wav_path, threshold, on_speech=None, wait_forever=False):
    """Record until the speaker goes quiet. Returns True if real speech was heard."""
    chunk = int(config.SAMPLE_RATE * CHUNK_SECONDS) * 2   # 16-bit mono
    preroll = collections.deque(maxlen=int(0.3 / CHUNK_SECONDS))
    frames, speech, silence, waited = [], 0.0, 0.0, 0.0
    stream = mic.open_stream(chunk)
    try:
        first = True
        while True:
            data = stream.read(chunk)
            if len(data) < chunk:
                if first:
                    raise RuntimeError("The mic gave no audio. Test it with: python mic.py "
                                       "(on the Pi also check MIC_DEVICE against `arecord -l`)")
                break
            first = False
            loud = rms(data) > threshold

            if not frames:                      # still waiting for speech to start
                preroll.append(data)
                if loud:
                    frames.extend(preroll)      # keep the start of the first word
                    speech = CHUNK_SECONDS
                    if on_speech:
                        on_speech()
                else:
                    waited += CHUNK_SECONDS
                    if not wait_forever and waited >= config.NO_SPEECH_TIMEOUT:
                        break
                continue

            frames.append(data)
            if loud:
                speech += CHUNK_SECONDS
                silence = 0.0
            else:
                silence += CHUNK_SECONDS
            if silence >= config.END_SILENCE_SECONDS:
                break
            if len(frames) * CHUNK_SECONDS >= config.MAX_RECORD_SECONDS:
                break
    finally:
        stream.close()

    if not frames:
        return False
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(config.SAMPLE_RATE)
        w.writeframes(b"".join(frames))
    return speech >= config.MIN_SPEECH_SECONDS


# ---------------------------------------------------------------- speech to text

def transcribe(wav_path):
    if not Path(config.WHISPER_BIN).exists():
        raise RuntimeError(f"Whisper not found at {config.WHISPER_BIN}. See WHISPER_BIN in config.py.")
    if not Path(config.WHISPER_MODEL).exists():
        raise RuntimeError(f"Whisper model not found at {config.WHISPER_MODEL}. See WHISPER_MODEL in config.py.")
    cmd = [str(config.WHISPER_BIN), "-m", str(config.WHISPER_MODEL), "-f", str(wav_path),
           "-l", config.WHISPER_LANG, "-t", str(config.WHISPER_THREADS), "-nt", "-np"]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"whisper failed: {out.stderr.strip()[-300:]}")
    text = " ".join(out.stdout.split())
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", text).strip()   # [BLANK_AUDIO], (music)
    if text.lower().strip(" .!,") in WHISPER_JUNK:
        return ""
    return text


# ---------------------------------------------------------------- LLM (see llm.py)

def is_unknown(answer):
    return not answer or answer.strip().upper().startswith("UNKNOWN")


def clean_for_speech(text):
    text = re.sub(r"[*#`_>|]", "", text)
    text = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", text)   # emoji
    return " ".join(text.split())


def ask_eve(text, history, kb, cloud_problem=None):
    """Find an answer, trying EVE's own knowledge before the internet.

    Returns (answer, source). source is "own knowledge", "local model" or
    "internet". If the cloud fails, answer is the LLMError to report.
    """
    # a) her own memory: knowledge.txt + learned.txt (instant, offline)
    answer = kb.answer(text)
    if answer:
        return answer, "own knowledge"

    # b) her own local AI model on the Pi (offline, slower)
    if config.USE_LOCAL_MODEL and llm.provider() != "ollama":
        try:
            answer = clean_for_speech(llm.ask(text, history, use="ollama"))
            if not is_unknown(answer):
                return answer, "local model"
            print("[local model] doesn't know, asking the internet")
        except llm.LLMError as e:
            print(f"[local model] skipped: {e}")

    # c) the internet (ChatGPT / Gemini)
    if cloud_problem:
        return "UNKNOWN", "no internet AI configured"
    try:
        source = "local model" if llm.provider() == "ollama" else "internet"
        return clean_for_speech(llm.ask(text, history)), source
    except llm.LLMError as e:
        return e, "internet"


# ---------------------------------------------------------------- text to speech

VOICE_ON = True   # --no-voice turns this off for desk testing


def speak(text, eyes, face="TALK"):
    if face:
        eyes.show(face)
    if not VOICE_ON:
        print(f"EVE says: {text}")
        return
    voice.say(text)


def confused(eyes, reply):
    """Show the question mark and say a short 'I don't know' line."""
    eyes.show("UNKNOWN")
    try:
        speak(reply, eyes, face=None)   # keep the "?" while talking
    except Exception as e:
        print(f"[tts] {e}")
    time.sleep(config.UNKNOWN_HOLD_SECONDS)


# ---------------------------------------------------------------- main loop

def make_waiter(trigger):
    if trigger == "touch":
        try:
            from gpiozero import Button
        except ImportError:
            sys.exit("gpiozero is missing. Use --trigger enter or install python3-gpiozero.")
        button = Button(config.TOUCH_GPIO, pull_up=None, active_state=True)

        def wait():
            button.wait_for_release()
            print("Touch EVE's base to talk...")
            button.wait_for_press()
        return wait
    if trigger == "enter":
        return lambda: input("Press Enter, then speak... ")
    return None   # voice: no trigger, recording waits for speech


def main():
    ap = argparse.ArgumentParser(description="EVE voice assistant")
    ap.add_argument("--trigger", choices=["touch", "enter", "voice"],
                    default="touch" if sys.platform.startswith("linux") else "enter",
                    help="what starts listening (default: touch sensor on the Pi, Enter key elsewhere)")
    ap.add_argument("--keyboard", action="store_true", help="type questions instead of speaking")
    ap.add_argument("--no-serial", action="store_true", help="no eyes and no servos (desk testing)")
    ap.add_argument("--no-servos", action="store_true", help="eyes on, servos off")
    ap.add_argument("--no-voice", action="store_true", help="print answers instead of speaking")
    args = ap.parse_args()

    eyes = Eyes(config.EYES_PORT, config.EYES_BAUD, enabled=not args.no_serial)
    servos = Servos(enabled=not (args.no_serial or args.no_servos))
    robot = RobotController(servos)
    global VOICE_ON
    VOICE_ON = not args.no_voice

    kb = Knowledge()
    problem = llm.check_setup()
    if problem:
        # EVE still works: robot commands, news and her own knowledge need no AI key
        print(f"[llm] warning: {problem}")
    else:
        print(f"Checking {llm.provider()} ({llm.model_name()}), "
              f"up to {config.LLM_CHECK_TIMEOUT_SECONDS} s ...")
        eyes.show("THINK")
        try:
            llm.ask("Say hi in two words.", [], timeout=config.LLM_CHECK_TIMEOUT_SECONDS)
            print("AI connection OK")
        except llm.LLMError as e:
            if llm.provider() == "ollama":
                sys.exit(f"{e}. Is Ollama running? Try: ollama serve")
            # No Wi-Fi yet is fine: robot commands and her own knowledge still work
            print(f"[llm] warning: {e}")
            print("[llm] EVE starts anyway and answers from her own knowledge. "
                  "Test the AI alone with: python llm.py")

    threshold = None if args.keyboard else measure_threshold()
    wait = None if args.keyboard else make_waiter(args.trigger)
    wav = TMP / "question.wav"
    history = []
    news = EcologyNews()
    last_was_news = False              # lets "more" ask for the next headlines
    eyes.show("IDLE")
    print("EVE is ready. Ctrl+C to quit.")

    while True:
        try:
            # 1. Get the question
            if args.keyboard:
                text = input("You: ").strip()
                if not text:
                    continue
                eyes.show("THINK")
            else:
                if wait:
                    wait()
                    eyes.show("LISTEN")
                    heard = record(wav, threshold)
                else:
                    heard = record(wav, threshold, on_speech=lambda: eyes.show("LISTEN"),
                                   wait_forever=True)
                    if not heard:            # just a noise, keep waiting quietly
                        eyes.show("IDLE")
                        continue
                eyes.show("THINK")           # three dots from here on
                text = transcribe(wav) if heard else ""
                print(f"You: {text}")

            if not text:
                confused(eyes, config.NOT_HEARD_REPLY)
                eyes.show("IDLE")
                continue

            # 2. Robot command? (never goes through the LLM)
            reply = robot.handle(text)
            if reply is not None:
                speak(reply, eyes)
                eyes.show("IDLE")
                continue

            # 3. Ecology news? (headlines from the feeds, never from the LLM)
            if is_news_request(text) or (last_was_news and is_more_request(text)):
                headlines = news.headlines()
                if headlines is None:
                    last_was_news = False
                    confused(eyes, config.NO_INTERNET_REPLY)
                else:
                    last_was_news = True
                    speak(headlines, eyes)
                eyes.show("IDLE")
                continue
            last_was_news = False

            # 4. General question: EVE's own knowledge first, internet only if needed
            answer, source = ask_eve(text, history, kb, problem)
            if isinstance(answer, llm.LLMError):
                print(f"[llm] {answer}")
                confused(eyes, answer.spoken)
                eyes.show("IDLE")
                continue
            print(f"EVE: {answer}")
            if is_unknown(answer):
                confused(eyes, config.UNKNOWN_REPLY)
                eyes.show("IDLE")
                continue
            if source == "internet":
                kb.learn(text, answer)       # next time she knows it herself

            history += [{"role": "user", "content": text}, {"role": "assistant", "content": answer}]
            history = history[-2 * config.HISTORY_TURNS:]
            speak(answer, eyes)
            eyes.show("IDLE")

        except (KeyboardInterrupt, EOFError):
            break
        except Exception as e:
            print(f"[error] {e}")
            eyes.show("UNKNOWN")
            time.sleep(config.UNKNOWN_HOLD_SECONDS)
            eyes.show("IDLE")

    robot.stop()
    eyes.show("IDLE")
    print("\nBye!")


if __name__ == "__main__":
    main()

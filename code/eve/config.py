"""EVE voice assistant settings. Edit these to match your Pi."""
import sys
from pathlib import Path

HOME = Path.home()

# ---- Speech to text: Whisper.cpp ----
WHISPER_BIN = HOME / "whisper.cpp/build/bin/whisper-cli"
if sys.platform == "win32":
    # Windows: unzip whisper-bin-x64.zip (whisper.cpp GitHub releases) into C:\Users\<you>\whisper.cpp
    _found = [p for p in (HOME / "whisper.cpp/Release/whisper-cli.exe",
                          HOME / "whisper.cpp/whisper-cli.exe",
                          HOME / "whisper.cpp/build/bin/Release/whisper-cli.exe") if p.exists()]
    WHISPER_BIN = _found[0] if _found else HOME / "whisper.cpp/Release/whisper-cli.exe"
WHISPER_MODEL = HOME / "whisper.cpp/models/ggml-base.en.bin"   # English-only, faster and more accurate
WHISPER_LANG = "en"
WHISPER_THREADS = 4            # Pi 5 has 4 cores

# ---- EVE's own knowledge (knowledge.py) ----
# EVE answers in this order and stops at the first one that knows:
#   1. her own memory: knowledge.txt (written by the team) + learned.txt (saved answers)
#   2. her own local AI model on the Pi (Ollama), if USE_LOCAL_MODEL is True
#   3. the cloud AI over the internet (LLM_PROVIDER below)
KNOWLEDGE_FILE = "knowledge.txt"
LEARNED_FILE = "learned.txt"
KNOWLEDGE_MIN_SCORE = 0.70     # 0..1. Higher = stricter (fewer wrong matches, more internet)
AUTO_LEARN = True              # save internet answers to learned.txt so EVE knows them next time
USE_LOCAL_MODEL = False        # True on the Pi with Ollama running: try the local model before the cloud

# ---- Cloud AI (llm.py): NVIDIA, DeepSeek, Claude, ChatGPT or Gemini over Wi-Fi ----
LLM_PROVIDER = "auto"          # "auto" (whichever key is in api_keys.py), "nvidia", "deepseek", "claude", "openai", "gemini" or "ollama"
NVIDIA_MODEL = "nvidia/nemotron-3.5-bolt-e4b"   # pick the fastest automatically with: python llm.py --nvidia
NVIDIA_MAX_TOKENS = 1500       # room for the model's thinking + a short answer
NVIDIA_THINKING = False        # False = ask the model to answer directly (much faster)
CLOUD_TIMEOUT_SECONDS = 30     # give up on the cloud AI after this long
LLM_CHECK_TIMEOUT_SECONDS = 15 # the connection test when EVE starts
DEEPSEEK_MODEL = "deepseek-chat"    # fast, no thinking step, cheap
CLAUDE_MODEL = "claude-haiku-5-5"   # fast and cheap, good for spoken answers
OPENAI_MODEL = "gpt-5-mini"
GEMINI_MODEL = "gemini-2.5-flash"
LLM_REASONING_EFFORT = "low"   # thinking models: keep thinking short so answers are fast ("" = model default)
CLOUD_MAX_TOKENS = 600         # includes the model's thinking, so higher than MAX_ANSWER_TOKENS
LLM_OFFLINE_REPLY = "I can't reach the internet right now, and I don't know that one myself."
LLM_KEY_REPLY = "My internet brain key is not working. Please check my settings."
LLM_SLOW_REPLY = "My internet brain is too slow right now. Please ask me again."
LLM_BUSY_REPLY = "My internet brain is busy right now. Please try again in a minute."

# ---- Local AI: Ollama + Qwen2.5 on the Pi ----
OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "qwen2.5:1.5b"  # setup_pi.sh downloads whatever is written here
MAX_ANSWER_TOKENS = 60         # 1-2 short sentences, keeps replies quick on a Pi 5
HISTORY_TURNS = 4              # how many past question/answer pairs EVE remembers
LLM_TIMEOUT_SECONDS = 90

SYSTEM_PROMPT = (
    "You are EVE, a small friendly robot. "
    "Always answer in English. "
    "Answer in one or two short sentences: the answer first, then a short reason or fun fact. "
    "Write plain flowing sentences, because it is spoken aloud. "
    "Do not use lists, markdown or emoji. "
    "If you do not know the answer, or the question makes no sense, "
    "reply with exactly one word: UNKNOWN"
)

# ---- Voice: Piper text to speech + sox robot effect ----
VOICES_DIR = HOME / "piper-voices"
PIPER_VOICE = "en_US-amy-medium"   # a name from VOICES_DIR, or a full path to an .onnx file
# Installed by setup_pi.sh: en_US-amy-medium, en_US-hfc_female-medium,
#                           en_US-kristin-medium, en_US-lessac-medium

VOICE_SPEED = 1.35     # Piper length scale: below 1 is faster, above 1 is slower
VOICE_NOISE = 0.1      # Piper noise scale: lower = flatter, more robotic intonation (default 0.667)
VOICE_CHIRP = True     # little rising beep before EVE talks
VOICE_VOLUME = 0.8     # 0.1-1.0; the MAX98357A has no volume control, so it's set here

VOICE_LEVEL = "eve"      # which effect below EVE uses: plain, mild, medium, strong, eve
VOICE_EFFECTS = {
    # sox effects. pitch = cents up (100 = 1 semitone); echo 4-9 ms = metallic;
    # tremolo = digital flutter; highpass/lowpass = small-speaker tone
    "plain":  "",
    "mild":   "pitch 450 echo 0.8 0.75 5 0.35 highpass 250 treble +4",
    "medium": "pitch 500 echo 0.8 0.7 6 0.45 tremolo 45 18 highpass 300 lowpass 7500 treble +4",
    "strong": "pitch 550 echo 0.8 0.7 4 0.6 echo 0.8 0.7 9 0.4 tremolo 60 30 highpass 350 lowpass 6500",
    "eve":    "pitch 650 tempo 0.9 phaser 0.8 0.74 3 0.4 0.5 -t highpass 300 lowpass 7000",
}

# Extra robot filter (in voice.py) that runs after the sox effect, for these levels.
# ring_hz:  robot "buzz" tone. 30-60 = deep Dalek-like, 80-150 = brighter, more metallic
# ring_mix: 0 = off, 1 = full robot (very hard to understand above ~0.8)
# crush:    1 = off, 2-4 = grainier digital sound
# bits:     16 = off, 8-10 = crunchy, 6 = very harsh
# metal_ms / metal: hollow "tin can" ring (metal 0 = off, max 0.8)
VOICE_ROBOT = {
    "eve": {"ring_hz": 90, "ring_mix": 0.55, "crush": 3, "bits": 9, "metal_ms": 3.5, "metal": 0.55},
}

# Said while the "?" is on the screen
UNKNOWN_REPLY = "Hmm, I'm not sure."
NOT_HEARD_REPLY = "Sorry, I didn't catch that."
UNKNOWN_HOLD_SECONDS = 2.0     # how long the "?" stays after speaking

# ---- Ecology news (the only part that needs internet) ----
NEWS_SOURCES = [
    ("The Guardian", "https://www.theguardian.com/environment/rss"),
    ("BBC", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
]
NEWS_TIMEOUT_SECONDS = 6
NEWS_CACHE_MINUTES = 30
NEWS_PER_SOURCE = 10
NEWS_HEADLINES = 2             # headlines read out per request
NO_INTERNET_REPLY = "I can't reach the news right now."
NEWS_ALL_TOLD_REPLY = "That's all the news I have for now."

# ---- Audio devices (find yours with `arecord -l` and `aplay -l`) ----
MIC_DEVICE = "plughw:CARD=Device,DEV=0"                # Adafruit USB mic usually shows up as "Device"
SPEAKER_DEVICE = "plughw:CARD=sndrpigooglevoi,DEV=0"   # MAX98357A via the googlevoicehat overlay
WINDOWS_MIC = None             # Windows only: None = default mic, or a number / part of the name from `python mic.py`

SAMPLE_RATE = 16000            # what Whisper wants
MIN_THRESHOLD = 300            # lowest loudness that counts as speech
THRESHOLD_FACTOR = 3.0         # speech must be this many times louder than room noise
END_SILENCE_SECONDS = 1.2      # stop recording after this much quiet
MIN_SPEECH_SECONDS = 0.3       # shorter sounds are ignored as noise
MAX_RECORD_SECONDS = 10
NO_SPEECH_TIMEOUT = 5          # touch/enter mode: give up if nobody talks

# ---- Hardware (pins from the EVE Pi 5 build sheet) ----
EYES_PORT = "/dev/ttyAMA0"     # GPIO14 -> ESP32-C6 RX
EYES_BAUD = 115200
TOUCH_GPIO = 17                # TTP223 through the 10k/20k divider

# ---- Servos: 3 x AGFRC B13DLM V2, driven straight from the Pi 5 pins ----
# Wires: black = GND (to servo supply - AND to a Pi GND pin)
#        red   = + from a separate 5-6 V servo supply (never the Pi's 5 V pin)
#        white = signal, to the GPIO below
SERVO_BACKEND = "hardware"     # "hardware" (pwm-pio overlay, smooth) or "software" (lgpio, may twitch)

# Pulse widths in microseconds. Start safe (1000-2000), then find the real limits of
# each joint with:  .venv/bin/python test_servos.py --calibrate <name>
# "invert": True flips the direction (the left arm is mounted mirrored).
# If you change a gpio here, also change its dtoverlay=pwm-pio line in /boot/firmware/config.txt.
SERVOS = {
    "right_arm": {"gpio": 12, "min_us": 1000, "center_us": 1520, "max_us": 2000, "invert": False},  # pin 32
    "left_arm":  {"gpio": 13, "min_us": 1000, "center_us": 1520, "max_us": 2000, "invert": True},   # pin 33
    "neck":      {"gpio": 6,  "min_us": 1000, "center_us": 1520, "max_us": 2000, "invert": False},  # pin 31
}

# Motions: list of (seconds, {servo: position}). Position -100..100:
# 0 = center, +100 = max_us side, -100 = min_us side. {} = hold still for that long.
MOTIONS = {
    "home": [(0.8, {"right_arm": 0, "left_arm": 0, "neck": 0})],
    "wave": [(0.5, {"right_arm": 80}),
             (0.3, {"right_arm": 50}), (0.3, {"right_arm": 90}),
             (0.3, {"right_arm": 50}), (0.3, {"right_arm": 90}),
             (0.6, {"right_arm": 0})],
    "raise_arms": [(0.7, {"right_arm": 90, "left_arm": 90}), (1.0, {}),
                   (0.7, {"right_arm": 0, "left_arm": 0})],
    "look_left":  [(0.5, {"neck": 60}), (0.8, {}), (0.5, {"neck": 0})],
    "look_right": [(0.5, {"neck": -60}), (0.8, {}), (0.5, {"neck": 0})],
}

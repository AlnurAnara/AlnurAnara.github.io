"""Robot commands for EVE: command parser -> safety checks -> servos.

The LLM never reaches this file. A servo only moves when the transcribed
text matches one of the fixed phrases below AND the safety checks pass.
The motions themselves (which servo goes where, how fast) are in config.MOTIONS.
"""
import re
import time

# motion name (from config.MOTIONS), trigger phrases
COMMANDS = [
    ("home",       [r"\bgo home\b", r"\breset\b"]),
    ("wave",       [r"\bwave\b", r"\bsay hi\b"]),
    ("raise_arms", [r"\braise (your )?arms\b", r"\barms up\b"]),
    ("look_left",  [r"\b(look|turn) left\b"]),
    ("look_right", [r"\b(look|turn) right\b"]),
]
STOP_PHRASES = [r"\bstop\b", r"\bfreeze\b"]

# Safety limits
MAX_COMMAND_WORDS = 6     # longer sentences are questions, not commands
COOLDOWN_SECONDS = 1.0    # gap between two motions
MAX_PER_MINUTE = 8        # protects the servos from overheating

REPLIES = {
    "ok":    "Okay!",
    "stop":  "Stopping.",
    "busy":  "I'm still moving.",
    "tired": "Let me rest for a moment.",
}


def is_short(text):
    return len(text.split()) <= MAX_COMMAND_WORDS


class RobotController:
    def __init__(self, servos):
        self.servos = servos
        self.last_command = 0.0
        self.recent = []

    def handle(self, text):
        """Return a reply to speak if `text` is a robot command, otherwise None."""
        t = text.lower().strip()
        now = time.monotonic()
        moving = self.servos.busy

        # Stop is always allowed while moving. When idle it must be a short
        # sentence, so "where is the bus stop?" still goes to the LLM.
        if any(re.search(p, t) for p in STOP_PHRASES) and (moving or is_short(t)):
            self.servos.stop()
            return REPLIES["stop"]

        if not is_short(t):
            return None
        name = next((n for n, pats in COMMANDS if any(re.search(p, t) for p in pats)), None)
        if name is None:
            return None

        # Safety checks
        if moving or now - self.last_command < COOLDOWN_SECONDS:
            return REPLIES["busy"]
        self.recent = [x for x in self.recent if now - x < 60]
        if len(self.recent) >= MAX_PER_MINUTE:
            return REPLIES["tired"]

        print(f"[robot] {name}")
        self.servos.run(name)
        self.last_command = now
        self.recent.append(now)
        return REPLIES["ok"]

    def stop(self):
        """Program is ending: go home and let the servos relax."""
        self.servos.park()

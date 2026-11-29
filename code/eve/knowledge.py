"""EVE's own knowledge: answer from her own memory first, before using the internet.

EVE's memory is two plain text files next to this one:

    knowledge.txt   facts the team writes by hand (about EVE, the team, the school,
                    ecology...). Edit it in any text editor.
    learned.txt     answers EVE got from the internet. She saves them here so the
                    next time someone asks the same thing she already knows it.
                    Delete a block (or the whole file) to make her forget.

File format (both files): one or more "Q:" lines, then one "A:" line.
A blank line separates entries. Lines starting with # are comments.

    Q: What is your name?
    Q: Who are you?
    A: I am EVE, a small robot built by students.

How matching works (no internet, no AI, fast on a Raspberry Pi):
  1. The question is cleaned: lower case, no punctuation, small words like
     "the" and "is" removed, plural "s" removed.
  2. It is compared with every Q: line:
         score = shared important words / all important words of both
     e.g. "what is your favorite color" vs "your favourite colour?" = 3/3 = 1.0
          "what is your favorite food"  vs "your favorite color"    = 2/4 = 0.5
     Words spelled almost the same count as shared (Whisper typos).
  3. The best score wins. If it is at least KNOWLEDGE_MIN_SCORE (config.py),
     EVE says that answer. Otherwise she doesn't know, and the question goes
     to the cloud AI.

Test it without the robot:
    python knowledge.py                   # type questions, see the score
"""
import difflib
import re
from pathlib import Path

import config

HERE = Path(__file__).resolve().parent

# Small words that don't change what a question is about.
# Question words (what, who, how...) are NOT here: "who are you" and "how are you" differ.
STOPWORDS = set("""
a an the is are am was were be been did could would should will shall may might
i me my yours we our us it its this that these those there here of in on at to for
from by with about as and or but so if then than please tell know hey ok okay eve
""".split())

# Different spellings of the same word
ALIASES = {"your": "you", "yourself": "you", "u": "you", "ur": "you",
           "favourite": "favorite", "colour": "color", "built": "made", "build": "made",
           "make": "made", "created": "made", "create": "made",
           "whats": "what", "whos": "who", "wheres": "where", "hows": "how",
           "explain": "what", "describe": "what", "define": "what", "meaning": "what"}

# Questions that depend on the moment: never saved to learned.txt
TIME_WORDS = re.compile(
    r"\b(today|tonight|tomorrow|yesterday|now|right now|current(ly)?|latest|recent(ly)?|"
    r"this (week|month|year)|time|date|weather|news|score)\b")


def normalize(text):
    text = text.lower().replace("'", "")
    return " ".join(re.findall(r"[a-z0-9]+", text))


def keywords(text):
    """The important words of a sentence (all words if it has no important ones)."""
    all_words = normalize(text).split()
    words = set()
    for w in all_words:
        if w in STOPWORDS:
            continue
        w = ALIASES.get(w, w)
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]                       # robots -> robot, plants -> plant
        words.add(w)
    return words or set(all_words)


def same_word(a, b):
    """Equal, or spelled almost the same (Whisper sometimes misspells a word)."""
    return a == b or (min(len(a), len(b)) >= 5 and
                      difflib.SequenceMatcher(None, a, b).ratio() >= 0.85)


def similarity(question, known):
    """Shared important words / all important words: 0.0 (nothing alike) .. 1.0 (same)."""
    q_words, k_words = keywords(question), keywords(known)
    shared = sum(1 for q in q_words if any(same_word(q, k) for k in k_words))
    total = len(q_words) + len(k_words) - shared
    return shared / total if total else 0.0


def load(path):
    """Read a Q:/A: file into a list of (questions, answer)."""
    entries, questions = [], []
    if not path.exists():
        return entries
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        tag, _, value = line.partition(":")
        tag, value = tag.strip().upper(), value.strip()
        if tag == "Q" and value:
            questions.append(value)
        elif tag == "A" and value and questions:
            entries.append((questions, value))
            questions = []
        else:
            print(f"[knowledge] {path.name} line {n} ignored: {line[:50]}")
    return entries


class Knowledge:
    def __init__(self):
        self.main_file = HERE / config.KNOWLEDGE_FILE
        self.learned_file = HERE / config.LEARNED_FILE
        self.reload()

    def reload(self):
        self.entries = load(self.main_file) + load(self.learned_file)
        print(f"[knowledge] {len(self.entries)} things EVE knows "
              f"({self.main_file.name} + {self.learned_file.name})")

    def best_match(self, question):
        """Return (score, matched_question, answer) of the closest entry."""
        best = (0.0, None, None)
        for questions, answer in self.entries:
            for known in questions:
                score = similarity(question, known)
                if score > best[0]:
                    best = (score, known, answer)
        return best

    def answer(self, question):
        """EVE's own answer, or None if she doesn't know it well enough."""
        score, known, answer = self.best_match(question)
        if score >= config.KNOWLEDGE_MIN_SCORE:
            print(f"[knowledge] match {score:.2f}: \"{known}\"")
            return answer
        if known:
            print(f"[knowledge] best match only {score:.2f} (\"{known}\"), not sure enough")
        return None

    def learn(self, question, answer):
        """Remember an answer from the internet, so next time EVE knows it herself."""
        if not config.AUTO_LEARN or len(keywords(question)) < 2:
            return                           # too short to be reused ("why?", "and that?")
        if TIME_WORDS.search(question.lower()):
            return                           # the answer would be wrong tomorrow
        question = " ".join(question.split())
        answer = " ".join(answer.split())
        with self.learned_file.open("a", encoding="utf-8") as f:
            f.write(f"\nQ: {question}\nA: {answer}\n")
        self.entries.append(([question], answer))
        print(f"[knowledge] learned: \"{question}\"")


if __name__ == "__main__":
    kb = Knowledge()
    print(f"Ask a question (Ctrl+C to quit). EVE answers from memory at score "
          f">= {config.KNOWLEDGE_MIN_SCORE}.")
    try:
        while True:
            q = input("You: ").strip()
            if q:
                score, known, answer = kb.best_match(q)
                verdict = "KNOWS" if score >= config.KNOWLEDGE_MIN_SCORE else "would ask the internet"
                print(f"  score {score:.2f} -> {verdict}")
                print(f"  closest: {known}\n  answer:  {answer}")
    except (KeyboardInterrupt, EOFError):
        print()

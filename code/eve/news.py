"""Ecology news for EVE: trusted RSS feeds -> short spoken headlines.

This is the only part of EVE that uses the internet. The headlines are read
out exactly as the news site wrote them, with the source name, and never go
through the LLM, so EVE can't make up news.
"""
import html
import random
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

import config

# "any ecology news?", "what's new with the climate", "tell me environment news"
TOPIC = r"(ecolog\w*|environment\w*|climate|nature|wildlife|planet|earth|green|conservation)"
ASK = r"(news|headlines?|what'?s new|latest|happening|updates?)"
MORE = r"^\s*(more|more news|next|next news|tell me more|anything else)\W*$"

ATOM = "{http://www.w3.org/2005/Atom}"


def is_news_request(text):
    t = text.lower()
    return bool(re.search(TOPIC, t) and re.search(ASK, t))


def is_more_request(text):
    return bool(re.search(MORE, text.lower()))


def clean(text):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return " ".join(text.split()).strip(" .")


def parse_feed(data):
    """Return headline titles from RSS or Atom XML, newest first."""
    root = ET.fromstring(data)
    items = root.findall(".//item") or root.findall(f".//{ATOM}entry")
    titles = []
    for item in items:
        title = item.findtext("title") or item.findtext(f"{ATOM}title")
        title = clean(title)
        if title and title not in titles:
            titles.append(title)
    return titles


def fetch(source):
    name, url = source
    req = urllib.request.Request(url, headers={"User-Agent": "EVE-robot/1.0"})
    with urllib.request.urlopen(req, timeout=config.NEWS_TIMEOUT_SECONDS) as r:
        return name, parse_feed(r.read())


class EcologyNews:
    def __init__(self, sources=config.NEWS_SOURCES):
        self.sources = sources
        self.cache = {}          # source name -> list of titles
        self.cache_time = 0.0
        self.told = set()        # headlines already read out, so "more" gives new ones

    def _refresh(self):
        if self.cache and time.monotonic() - self.cache_time < config.NEWS_CACHE_MINUTES * 60:
            return
        # All feeds at the same time, so the slowest one sets the wait, not the sum
        with ThreadPoolExecutor(max_workers=len(self.sources)) as pool:
            jobs = [pool.submit(fetch, s) for s in self.sources]
        cache = {}
        for job in jobs:
            try:
                name, titles = job.result()
                if titles:
                    cache[name] = titles[:config.NEWS_PER_SOURCE]
            except Exception as e:
                print(f"[news] a feed failed: {e}")
        if cache:                # keep the old headlines if every feed failed
            self.cache, self.cache_time = cache, time.monotonic()

    def headlines(self):
        """Return a sentence to speak, or None when there is no internet."""
        self._refresh()
        if not self.cache:
            return None
        # One fresh headline from each source, in a random source order
        picks = []
        names = list(self.cache)
        random.shuffle(names)
        for name in names:
            fresh = [t for t in self.cache[name] if t not in self.told]
            if fresh:
                picks.append((name, fresh[0]))
            if len(picks) == config.NEWS_HEADLINES:
                break
        if not picks:
            return config.NEWS_ALL_TOLD_REPLY
        self.told.update(t for _, t in picks)
        parts = [f"From {name}: {title}." for name, title in picks]
        return "Here is the latest ecology news. " + " ".join(parts)

#!/usr/bin/env python3
"""Microphone input for EVE that works on the Raspberry Pi and on Windows.

    Pi / Linux : `arecord` (ALSA), device from MIC_DEVICE in config.py
    Windows    : the built-in Windows sound API (winmm), no pip install needed;
                 device from WINDOWS_MIC in config.py (None = Windows default mic)

Every backend gives raw 16-bit mono audio at config.SAMPLE_RATE.

    python mic.py            list the microphones Windows sees, then show a live level meter
"""
import array
import ctypes
import math
import shutil
import subprocess
import sys
import time

import config


def backend():
    """Which recorder this computer uses: "arecord" or "winmm"."""
    if sys.platform == "win32":
        return "winmm"
    if shutil.which("arecord"):
        return "arecord"
    raise RuntimeError("No recorder found. On the Pi install it with: sudo apt install alsa-utils")


def describe():
    if backend() == "winmm":
        mic = getattr(config, "WINDOWS_MIC", None)
        return "Windows default mic" if mic is None else f"Windows mic {mic!r}"
    return config.MIC_DEVICE


# ---------------------------------------------------------------- Linux: arecord

class _Arecord:
    def __init__(self):
        cmd = ["arecord", "-q", "-D", config.MIC_DEVICE, "-f", "S16_LE",
               "-r", str(config.SAMPLE_RATE), "-c", "1", "-t", "raw"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)

    def read(self, nbytes):
        return self.proc.stdout.read(nbytes)

    def close(self):
        self.proc.terminate()
        self.proc.wait()


# ---------------------------------------------------------------- Windows: winmm

WAVE_MAPPER = 0xFFFFFFFF
WHDR_DONE = 0x00000001


class _WaveFormat(ctypes.Structure):
    _fields_ = [("wFormatTag", ctypes.c_ushort), ("nChannels", ctypes.c_ushort),
                ("nSamplesPerSec", ctypes.c_uint32), ("nAvgBytesPerSec", ctypes.c_uint32),
                ("nBlockAlign", ctypes.c_ushort), ("wBitsPerSample", ctypes.c_ushort),
                ("cbSize", ctypes.c_ushort)]


class _WaveHdr(ctypes.Structure):
    _fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", ctypes.c_uint32),
                ("dwBytesRecorded", ctypes.c_uint32), ("dwUser", ctypes.c_size_t),
                ("dwFlags", ctypes.c_uint32), ("dwLoops", ctypes.c_uint32),
                ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]


class _WaveInCaps(ctypes.Structure):
    _fields_ = [("wMid", ctypes.c_ushort), ("wPid", ctypes.c_ushort),
                ("vDriverVersion", ctypes.c_uint32), ("szPname", ctypes.c_wchar * 32),
                ("dwFormats", ctypes.c_uint32), ("wChannels", ctypes.c_ushort),
                ("wReserved1", ctypes.c_ushort)]


def _winmm():
    w = ctypes.WinDLL("winmm")
    H = ctypes.c_void_p
    w.waveInGetNumDevs.restype = ctypes.c_uint
    w.waveInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(_WaveInCaps), ctypes.c_uint]
    w.waveInOpen.argtypes = [ctypes.POINTER(H), ctypes.c_uint, ctypes.POINTER(_WaveFormat),
                             ctypes.c_size_t, ctypes.c_size_t, ctypes.c_uint32]
    for name in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
        getattr(w, name).argtypes = [H, ctypes.POINTER(_WaveHdr), ctypes.c_uint]
    for name in ("waveInStart", "waveInReset", "waveInClose"):
        getattr(w, name).argtypes = [H]
    for name in ("waveInGetDevCapsW", "waveInOpen", "waveInPrepareHeader", "waveInUnprepareHeader",
                 "waveInAddBuffer", "waveInStart", "waveInReset", "waveInClose"):
        getattr(w, name).restype = ctypes.c_uint
    return w


def windows_mics():
    """[(index, name)] of the microphones Windows knows about."""
    w = _winmm()
    mics = []
    for i in range(w.waveInGetNumDevs()):
        caps = _WaveInCaps()
        if w.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            mics.append((i, caps.szPname))
    return mics


def _windows_device_id():
    want = getattr(config, "WINDOWS_MIC", None)
    if want is None:
        return WAVE_MAPPER
    if isinstance(want, int):
        return want
    for i, name in windows_mics():          # a piece of the name, e.g. "USB"
        if str(want).lower() in name.lower():
            return i
    raise RuntimeError(f"No Windows mic matches WINDOWS_MIC={want!r}. "
                       "Run `python mic.py` to see the names.")


class _WinMM:
    BUFFERS = 8

    def __init__(self, chunk_bytes=960):
        self.w = _winmm()
        fmt = _WaveFormat(1, 1, config.SAMPLE_RATE, config.SAMPLE_RATE * 2, 2, 16, 0)
        self.h = ctypes.c_void_p()
        err = self.w.waveInOpen(ctypes.byref(self.h), _windows_device_id(), ctypes.byref(fmt), 0, 0, 0)
        if err:
            raise RuntimeError(f"Windows could not open the microphone (error {err}). Is a mic plugged "
                               "in, and is mic access allowed in Settings > Privacy > Microphone?")
        self.bufs, self.hdrs = [], []
        for _ in range(self.BUFFERS):
            buf = ctypes.create_string_buffer(chunk_bytes)
            hdr = _WaveHdr()
            hdr.lpData = ctypes.addressof(buf)
            hdr.dwBufferLength = chunk_bytes
            self.bufs.append(buf)
            self.hdrs.append(hdr)
            self._queue(hdr)
        self.next = 0                       # buffers come back in the order they were queued
        self.pending = b""
        self.w.waveInStart(self.h)

    def _queue(self, hdr):
        hdr.dwFlags = 0
        hdr.dwBytesRecorded = 0
        self.w.waveInPrepareHeader(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))
        self.w.waveInAddBuffer(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))

    def _take(self):
        hdr, buf = self.hdrs[self.next], self.bufs[self.next]
        deadline = time.monotonic() + 3
        while not hdr.dwFlags & WHDR_DONE:
            if time.monotonic() > deadline:
                return b""                  # the mic stopped sending audio
            time.sleep(0.005)
        data = buf.raw[:hdr.dwBytesRecorded]
        self.w.waveInUnprepareHeader(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))
        self._queue(hdr)
        self.next = (self.next + 1) % self.BUFFERS
        return data

    def read(self, nbytes):
        while len(self.pending) < nbytes:
            data = self._take()
            if not data:
                break
            self.pending += data
        out, self.pending = self.pending[:nbytes], self.pending[nbytes:]
        return out

    def close(self):
        self.w.waveInReset(self.h)
        for hdr in self.hdrs:
            self.w.waveInUnprepareHeader(self.h, ctypes.byref(hdr), ctypes.sizeof(hdr))
        self.w.waveInClose(self.h)


# ---------------------------------------------------------------- public

def open_stream(chunk_bytes=960):
    """Start the mic. Use .read(n) for n bytes of audio and .close() when done."""
    return _WinMM(chunk_bytes) if backend() == "winmm" else _Arecord()


def record_seconds(seconds):
    """Record a fixed time and return the raw audio bytes."""
    need = int(config.SAMPLE_RATE * seconds) * 2
    stream = open_stream()
    try:
        return stream.read(need)
    finally:
        stream.close()


def rms(data):
    samples = array.array("h", data[: len(data) // 2 * 2])
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


if __name__ == "__main__":
    print(f"Recorder: {backend()}  ({describe()})")
    if backend() == "winmm":
        for i, name in windows_mics():
            print(f"  {i}: {name}")
        print("Pick one with WINDOWS_MIC in config.py (a number or part of the name).")
    print("Live level for 10 s, talk now (Ctrl+C to stop):")
    stream = open_stream()
    try:
        for _ in range(100):
            level = rms(stream.read(int(config.SAMPLE_RATE * 0.1) * 2))
            bar = "#" * min(60, int(level / 100))
            print(f"\r{level:6.0f} {bar:<60}", end="", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        stream.close()
    print()

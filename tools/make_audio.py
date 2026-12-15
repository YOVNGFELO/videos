"""Genera música y efectos 100 % originales (sintetizados) para el Short.

Uso: python3 tools/make_audio.py public/audio
Crea beat.wav (boom-bap oscuro, 88 BPM, 62 s), whoosh.wav, impact.wav, shot.wav.
"""
import sys
import wave
from pathlib import Path

import numpy as np

SR = 48000
rng = np.random.default_rng(50)


def save(path, x):
    x = np.clip(x, -1, 1)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())


def env(n, a=0.005, d=0.2):
    t = np.arange(n) / SR
    return np.minimum(t / a, 1) * np.exp(-t / d)


def lowpass(x, k):
    return np.convolve(x, np.ones(k) / k, mode="same")


def kick(n=int(0.45 * SR)):
    t = np.arange(n) / SR
    f = 45 + 110 * np.exp(-t * 28)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * env(n, 0.002, 0.22) * 1.0


def snare(n=int(0.3 * SR)):
    t = np.arange(n) / SR
    noise = rng.standard_normal(n) * env(n, 0.001, 0.09)
    tone = np.sin(2 * np.pi * 190 * t) * env(n, 0.001, 0.05)
    return (noise * 0.55 + tone * 0.5)


def hat(n=int(0.06 * SR)):
    x = rng.standard_normal(n)
    x = x - lowpass(x, 6)
    return x * env(n, 0.001, 0.015) * 0.25


def note(freq, dur, vol=0.12):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = sum(np.sin(2 * np.pi * freq * h * t) / h**1.4 for h in range(1, 6))
    return x * env(n, 0.004, dur / 2.5) * vol


def pad(freqs, dur, vol=0.05):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = sum(np.sin(2 * np.pi * f * t + np.sin(2 * np.pi * 0.3 * t)) for f in freqs)
    a = np.minimum(t / 0.6, 1) * np.minimum((dur - t) / 0.6, 1)
    return x * a * vol


def add(buf, x, at):
    i = int(at * SR)
    j = min(len(buf), i + len(x))
    if i < len(buf):
        buf[i:j] += x[: j - i]


def beat(total=62.0, bpm=88):
    buf = np.zeros(int(total * SR))
    beat_s = 60 / bpm
    bar = beat_s * 4
    # progresión menor oscura: Am - F - Dm - E
    roots = [220.0, 174.61, 146.83, 164.81]
    chords = [[220, 261.63, 329.63], [174.61, 220, 261.63], [146.83, 174.61, 220], [164.81, 207.65, 246.94]]
    melody = [659.25, 523.25, 587.33, 493.88]
    nbars = int(total / bar) + 1
    for b in range(nbars):
        t0 = b * bar
        c = b % 4
        add(buf, pad([f / 2 for f in chords[c]], bar, 0.035), t0)
        add(buf, note(roots[c] / 4, bar * 0.9, 0.22), t0)  # bajo
        drums = b >= 1  # intro de 1 compás solo con pad/piano
        for k in range(4):
            tb = t0 + k * beat_s
            add(buf, note(chords[c][k % 3] * 2, beat_s, 0.05), tb + beat_s / 2)
            if drums:
                if k in (0, 2):
                    add(buf, kick(), tb)
                if k == 2 and b % 2:
                    add(buf, kick() * 0.7, tb + beat_s * 0.75)
                if k in (1, 3):
                    add(buf, snare(), tb)
                for s in range(2):
                    sw = 0.0 if s == 0 else beat_s * 0.56
                    add(buf, hat(), tb + sw)
        add(buf, note(melody[c], beat_s * 1.5, 0.06), t0 + beat_s * 2.5)
    # fade out
    n = len(buf)
    fo = int(2.5 * SR)
    buf[-fo:] *= np.linspace(1, 0, fo)
    buf /= np.max(np.abs(buf)) * 1.12
    # pequeña anchura estéreo
    l = buf
    r = np.roll(buf, int(0.012 * SR)) * 0.9 + buf * 0.1
    return np.stack([l, r], 1)


def whoosh(dur=0.6):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = rng.standard_normal(n)
    out = np.zeros(n)
    for i, k in enumerate(np.linspace(40, 4, 8)):
        seg = slice(i * n // 8, (i + 1) * n // 8)
        out[seg] = lowpass(x, int(k))[seg]
    a = np.sin(np.pi * t / dur) ** 2
    return out * a * 1.4


def impact(dur=1.2):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 30 + 70 * np.exp(-t * 6)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.002, 0.45)
    x += lowpass(rng.standard_normal(n), 3) * env(n, 0.001, 0.05) * 0.6
    return x * 0.9


def shot(dur=0.5):
    n = int(dur * SR)
    t = np.arange(n) / SR
    crack = rng.standard_normal(n) * env(n, 0.0005, 0.03)
    body = lowpass(rng.standard_normal(n), 12) * env(n, 0.001, 0.12) * 2
    boom = np.sin(2 * np.pi * (60 + 80 * np.exp(-t * 30)) * t) * env(n, 0.001, 0.15)
    return (crack * 0.7 + body * 0.6 + boom * 0.6) * 0.8


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "public/audio")
    out.mkdir(parents=True, exist_ok=True)
    save(out / "beat.wav", beat())
    save(out / "whoosh.wav", whoosh())
    save(out / "impact.wav", impact())
    save(out / "shot.wav", shot())
    print("ok", sorted(p.name for p in out.iterdir()))

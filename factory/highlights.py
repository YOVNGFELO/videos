"""Detección automática de fragmentos interesantes."""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

import numpy as np

HOOK_WORDS = {
    "mira", "oye", "jaja", "jajaja", "no puede ser", "wow", "dios", "bro", "loco", "brutal",
    "en serio", "qué", "cómo", "nunca", "siempre", "primera vez", "secreto", "verdad",
    "pana", "cabrón", "diablo", "wepa", "acho", "mano", "parce", "socio",
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


@dataclass
class Highlight:
    start: float
    end: float
    score: float
    reasons: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start


def _zscore(x: np.ndarray) -> np.ndarray:
    sd = x.std()
    return (x - x.mean()) / sd if sd > 1e-6 else np.zeros_like(x)


def find_highlights(analysis: dict, duration_s: float, min_len: float = 12,
                    max_len: float = 30, top_k: int = 5, entities: list[str] | None = None,
                    mode: str = "speech") -> list[Highlight]:
    """Puntúa ventanas y devuelve los mejores fragmentos sin solaparse.

    mode="speech": material propio con voz (gancho verbal, energía, escenas).
    mode="music": catálogo (zona de mayor energía sostenida alineada a beats).
    """
    hop = analysis.get("energy", {}).get("hop_s", 0.5)
    energy = np.array(analysis.get("energy", {}).get("db", []), dtype=float)
    if duration_s is None or duration_s < min_len:
        return [Highlight(0.0, float(duration_s or 0), 0.0, ["fuente corta: completa"])] if duration_s else []
    words = (analysis.get("transcript") or {}).get("words", [])
    scenes = analysis.get("scenes", [])
    beats = (analysis.get("beats") or {}).get("beats", [])
    ents = [_norm(e) for e in (entities or [])]

    ez = _zscore(energy) if energy.size else np.zeros(int(duration_s / hop) + 1)
    win_lengths = sorted({min_len, (min_len + max_len) / 2, max_len})
    cands: list[Highlight] = []
    step = 1.0
    t = 0.0
    while t + min_len <= duration_s:
        for L in win_lengths:
            end = min(t + L, duration_s)
            if end - t < min_len:
                continue
            a, b = int(t / hop), max(int(t / hop) + 1, int(end / hop))
            seg = ez[a:b] if b <= len(ez) else ez[a:]
            reasons, score = [], 0.0
            if seg.size:
                e_mean = float(seg.mean())
                score += 1.0 * e_mean
                head = ez[a:a + max(1, int(3 / hop))]
                if head.size and float(head.mean()) > 0.5:
                    score += 0.6
                    reasons.append("arranque con energía")
            if mode == "speech" and words:
                inside = [w for w in words if t <= w["start"] < end]
                density = len(inside) / max(1.0, end - t)
                score += 0.4 * min(density, 3.5)
                first = " ".join(_norm(w["w"]) for w in inside[:12])
                txt = " ".join(_norm(w["w"]) for w in inside)
                hooks = [h for h in HOOK_WORDS if _norm(h) in first]
                if hooks:
                    score += 0.8
                    reasons.append(f"gancho verbal: {hooks[0]}")
                ent_hits = [e for e in ents if e and e in txt]
                if ent_hits:
                    score += 0.7
                    reasons.append(f"menciona {ent_hits[0]}")
                if inside and inside[0]["start"] - t > 1.5:
                    score -= 0.5  # empieza en silencio
            if mode == "music" and beats:
                near = min(beats, key=lambda bt: abs(bt - t))
                if abs(near - t) < 0.25:
                    score += 0.3
                    reasons.append("empieza en beat")
            sc = [s for s in scenes if t < s < end]
            if sc:
                score += 0.15 * min(len(sc) / max(1.0, (end - t) / 3), 2)
            cands.append(Highlight(round(t, 2), round(end, 2), round(score, 3), reasons))
        t += step

    cands.sort(key=lambda h: h.score, reverse=True)
    chosen: list[Highlight] = []
    for c in cands:
        s = _snap(c, words, beats, duration_s, mode)
        if all(s.end <= o.start or s.start >= o.end for o in chosen):
            chosen.append(s)
        if len(chosen) >= top_k:
            break
    return chosen


def _snap(h: Highlight, words: list[dict], beats: list[float], dur: float, mode: str) -> Highlight:
    """Ajusta los bordes a inicios de frase (voz) o a beats (música)."""
    start, end = h.start, h.end
    if mode == "speech" and words:
        before = [w for w in words if w["start"] <= start + 0.3]
        if before:
            # retrocede hasta el inicio de la palabra que tras una pausa >0.35 s
            idx = len(before) - 1
            while idx > 0 and before[idx]["start"] - before[idx - 1]["end"] < 0.35 and start - before[idx]["start"] < 2.5:
                idx -= 1
            start = max(0.0, before[idx]["start"] - 0.05)
        after = [w for w in words if w["end"] >= end - 0.3]
        if after:
            end = min(dur, after[0]["end"] + 0.25)
    elif mode == "music" and beats:
        start = min(beats, key=lambda b: abs(b - start))
        end = min(beats, key=lambda b: abs(b - end))
        if end - start < 5:
            end = min(dur, start + h.duration)
    return Highlight(round(start, 2), round(end, 2), h.score, h.reasons)

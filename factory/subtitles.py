"""Subtítulos dinámicos ASS (palabra a palabra) y textos en pantalla."""
from __future__ import annotations

from pathlib import Path


def _ts(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _esc(text: str) -> str:
    return (text.replace("\\", "/").replace("{", "(").replace("}", ")")
            .replace("\n", "\\N"))


def build_ass(cfg, words: list[dict], out: Path, hook_text: str | None = None,
              overlays: list[dict] | None = None, width: int = 1080, height: int = 1920,
              font: str = "DejaVu Sans") -> Path:
    """words: [{'w','start','end'}] en tiempo de SALIDA.
    overlays: [{'text','start','end','style': 'Top'|'Center'|'Badge'}]"""
    size = cfg.get("style.subtitle_size", 92)
    prim = cfg.get("style.subtitle_primary", "&H00FFFFFF")
    hi = cfg.get("style.subtitle_highlight", "&H0000E5FF")
    outline = cfg.get("style.subtitle_outline", 6)
    margin_v = cfg.get("style.subtitle_margin_v", 520)
    n = max(1, int(cfg.get("style.words_per_caption", 3)))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font},{size},{prim},{hi},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{outline},3,2,60,60,{margin_v},1
Style: Hook,{font},{int(size*0.95)},&H00FFFFFF,&H00FFFFFF,&H00000000,&HC0000000,-1,0,0,0,100,100,0,0,3,18,0,8,70,70,260,1
Style: Top,{font},{int(size*0.75)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,3,14,0,8,70,70,180,1
Style: Center,{font},{int(size*1.25)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,8,4,5,60,60,0,1
Style: Badge,{font},{int(size*1.6)},{hi},{hi},&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,9,4,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines: list[str] = []
    clean = [w for w in words if w.get("w", "").strip()]
    for gi in range(0, len(clean), n):
        group = clean[gi:gi + n]
        g_end = group[-1]["end"]
        nxt = clean[gi + n]["start"] if gi + n < len(clean) else g_end + 0.4
        for wi, w in enumerate(group):
            start = w["start"]
            end = group[wi + 1]["start"] if wi + 1 < len(group) else min(nxt, g_end + 0.4)
            if end <= start:
                end = start + 0.08
            parts = []
            for wj, x in enumerate(group):
                txt = _esc(x["w"].upper())
                if wj == wi:
                    parts.append(f"{{\\c{hi}\\fscx112\\fscy112}}{txt}{{\\c{prim}\\fscx100\\fscy100}}")
                else:
                    parts.append(txt)
            pop = "{\\t(0,80,\\fscx105\\fscy105)\\t(80,160,\\fscx100\\fscy100)}" if wi == 0 else ""
            lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Caption,,0,0,0,,{pop}{' '.join(parts)}")

    if hook_text:
        dur = float(cfg.get("style.hook_text_seconds", 2.5))
        lines.append(f"Dialogue: 2,{_ts(0)},{_ts(dur)},Hook,,0,0,0,,"
                     f"{{\\fad(0,200)}}{_esc(hook_text.upper())}")
    for o in overlays or []:
        style = o.get("style", "Top")
        lines.append(f"Dialogue: 1,{_ts(o['start'])},{_ts(o['end'])},{style},,0,0,0,,"
                     f"{{\\fad(120,120)}}{_esc(o['text'])}")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return out


def words_in_range(words: list[dict], start: float, end: float, offset: float) -> list[dict]:
    """Recorta palabras de una fuente y las pasa a tiempo de salida."""
    out = []
    for w in words:
        if w["start"] >= start and w["end"] <= end + 0.05:
            out.append({"w": w["w"], "start": round(w["start"] - start + offset, 3),
                        "end": round(min(w["end"], end) - start + offset, 3)})
    return out


def words_from_text(text: str, duration: float, offset: float = 0.0) -> list[dict]:
    """Reparte un texto de forma uniforme (fallback sin marcas de tiempo)."""
    toks = text.split()
    if not toks:
        return []
    per = duration / len(toks)
    return [{"w": t, "start": round(offset + i * per, 3), "end": round(offset + (i + 1) * per, 3)}
            for i, t in enumerate(toks)]

import React from "react";
import {
  AbsoluteFill,
  Img,
  interpolate,
  random,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { C, FONT, H, SUB, W, ZOOM_PUNCH } from "./theme";

/** Fondo animado: degradado + rejilla en perspectiva + partículas. */
export const MotionBg: React.FC<{ tint?: string }> = ({ tint = C.yellow }) => {
  const f = useCurrentFrame();
  const shift = (f * 2) % 120;
  return (
    <AbsoluteFill style={{ background: C.bg, overflow: "hidden" }}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 50% 42%, ${tint}22 0%, transparent 55%)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: -W / 2,
          width: W * 2,
          top: H * 0.55,
          height: H,
          transform: "perspective(600px) rotateX(62deg)",
          transformOrigin: "top",
          backgroundImage: `linear-gradient(${tint}33 2px, transparent 2px), linear-gradient(90deg, ${tint}33 2px, transparent 2px)`,
          backgroundSize: "120px 120px",
          backgroundPosition: `0 ${shift}px`,
          maskImage: "linear-gradient(to bottom, black, transparent 70%)",
        }}
      />
      {new Array(28).fill(0).map((_, i) => {
        const x = random(`x${i}`) * W;
        const sp = 0.6 + random(`s${i}`) * 1.6;
        const y = (H - ((f * sp + random(`y${i}`) * H) % H)) | 0;
        const s = 3 + random(`z${i}`) * 6;
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: x,
              top: y,
              width: s,
              height: s,
              borderRadius: s,
              background: tint,
              opacity: 0.25 + random(`o${i}`) * 0.4,
            }}
          />
        );
      })}
    </AbsoluteFill>
  );
};

/** Foto real con Ken Burns, tratamiento (b/n, duotono) y zoom punch de entrada. */
export const Photo: React.FC<{
  src: string;
  dur: number;
  bw?: boolean;
  tint?: string;
  from?: number;
  to?: number;
  focusY?: string;
  style?: React.CSSProperties;
}> = ({ src, dur, bw, tint, from = 1.08, to = 1.22, focusY = "30%", style }) => {
  const f = useCurrentFrame();
  const s = interpolate(f, [0, dur], [from, to]);
  return (
    <AbsoluteFill style={{ overflow: "hidden", ...style }}>
      <Img
        src={staticFile(src)}
        style={{
          width: "100%",
          height: "100%",
          objectFit: "cover",
          objectPosition: `50% ${focusY}`,
          transform: `scale(${s})`,
          filter: bw ? "grayscale(1) contrast(1.25) brightness(0.85)" : "contrast(1.1) saturate(1.1)",
        }}
      />
      {tint && <AbsoluteFill style={{ background: tint, mixBlendMode: "multiply", opacity: 0.55 }} />}
    </AbsoluteFill>
  );
};

/** Entrada con muelle + zoom punch (escala 1.12 → 1). */
export const Punch: React.FC<{ delay?: number; children: React.ReactNode; style?: React.CSSProperties }> = ({
  delay = 0,
  children,
  style,
}) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame: f - delay, fps, config: { damping: 12, stiffness: 180 } });
  const sc = interpolate(p, [0, 1], [ZOOM_PUNCH + 0.5, 1]);
  return (
    <div style={{ transform: `scale(${sc})`, opacity: interpolate(p, [0, 0.3], [0, 1], { extrapolateRight: "clamp" }), ...style }}>
      {children}
    </div>
  );
};

/** Texto que entra deslizando desde abajo con máscara. */
export const SlideUp: React.FC<{ delay?: number; children: React.ReactNode; style?: React.CSSProperties }> = ({
  delay = 0,
  children,
  style,
}) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame: f - delay, fps, config: { damping: 16 } });
  return (
    <div style={{ overflow: "hidden", ...style }}>
      <div style={{ transform: `translateY(${(1 - p) * 110}%)` }}>{children}</div>
    </div>
  );
};

export const Big: React.FC<{ size?: number; color?: string; children: React.ReactNode; style?: React.CSSProperties }> = ({
  size = 140,
  color = C.white,
  children,
  style,
}) => (
  <div
    style={{
      fontFamily: FONT,
      fontWeight: 900,
      fontSize: size,
      lineHeight: 0.95,
      color,
      textAlign: "center",
      textTransform: "uppercase",
      letterSpacing: -2,
      textShadow: "0 8px 30px rgba(0,0,0,0.6)",
      ...style,
    }}
  >
    {children}
  </div>
);

/** Etiqueta amarilla tipo "lower third". */
export const Tag: React.FC<{ children: React.ReactNode; bg?: string; color?: string; size?: number }> = ({
  children,
  bg = C.yellow,
  color = "#000",
  size = 46,
}) => (
  <span
    style={{
      display: "inline-block",
      background: bg,
      color,
      fontFamily: FONT,
      fontWeight: 900,
      fontSize: size,
      padding: "10px 26px",
      textTransform: "uppercase",
      transform: "skewX(-8deg)",
      whiteSpace: "nowrap",
    }}
  >
    {children}
  </span>
);

/** Contador numérico animado. */
export const Counter: React.FC<{ to: number; dur: number; delay?: number; pad?: number }> = ({ to, dur, delay = 0, pad = 0 }) => {
  const f = useCurrentFrame();
  const v = Math.round(
    interpolate(f - delay, [0, dur], [0, to], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: (t) => 1 - Math.pow(1 - t, 3),
    })
  );
  return <>{String(v).padStart(pad, "0")}</>;
};

/** Grano de película + viñeta + líneas de escaneo. */
export const FilmLook: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <svg width={W} height={H} style={{ position: "absolute", opacity: 0.13, mixBlendMode: "overlay" }}>
        <filter id="g">
          <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed={f % 12} />
        </filter>
        <rect width="100%" height="100%" filter="url(#g)" />
      </svg>
      <AbsoluteFill
        style={{ background: "radial-gradient(ellipse at center, transparent 50%, rgba(0,0,0,0.75) 100%)" }}
      />
    </AbsoluteFill>
  );
};

/** Destello blanco en los cortes. */
export const Flash: React.FC<{ at: number; color?: string; len?: number }> = ({ at, color = "#fff", len = 6 }) => {
  const f = useCurrentFrame();
  const o = interpolate(f, [at, at + 1, at + len], [0, 0.85, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return <AbsoluteFill style={{ background: color, opacity: o, pointerEvents: "none" }} />;
};

/** Cabecera fija de la serie. */
export const Header: React.FC = () => (
  <div style={{ position: "absolute", top: 150, width: "100%", textAlign: "center" }}>
    <div style={{ fontFamily: FONT, fontWeight: 900, fontSize: 58, color: C.white, letterSpacing: -1, textShadow: "0 4px 18px #000" }}>
      LA DURA VIDA DE 50 CENT
    </div>
    <div style={{ fontFamily: FONT, fontWeight: 900, fontSize: 58, color: C.yellow, letterSpacing: -1, textShadow: "0 4px 18px #000" }}>
      ANTES DE SER FAMOSO
    </div>
  </div>
);

/** Subtítulos karaoke: grupos de 3 palabras (nunca cruzan un corte), palabra actual en amarillo, contorno 6. */
export type Word = { w: string; start: number; end: number };
export const Captions: React.FC<{ groups: { words: Word[]; until: number }[] }> = ({ groups }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const g = groups.find((gr) => f >= gr.words[0].start && f < gr.until);
  if (!g) return null;
  const p = spring({ frame: f - g.words[0].start, fps, config: { damping: 14, stiffness: 220 } });
  return (
    <div
      style={{
        position: "absolute",
        bottom: SUB.marginBottom,
        left: 60,
        right: 60,
        display: "flex",
        flexWrap: "wrap",
        justifyContent: "center",
        columnGap: 26,
        transform: `scale(${interpolate(p, [0, 1], [0.8, 1])})`,
      }}
    >
      {g.words.map((x, i) => {
        const active = f >= x.start && (i === g.words.length - 1 || f < g.words[i + 1].start);
        return (
          <span
            key={i}
            style={{
              fontFamily: FONT,
              fontWeight: 800,
              fontSize: SUB.size,
              color: active ? C.yellow : C.white,
              WebkitTextStroke: `${SUB.outline * 2}px #000`,
              paintOrder: "stroke fill",
              textTransform: "uppercase",
              lineHeight: 1.15,
              transform: active ? "scale(1.06)" : "none",
            }}
          >
            {x.w}
          </span>
        );
      })}
    </div>
  );
};

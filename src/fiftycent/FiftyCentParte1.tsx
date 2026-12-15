import React from "react";
import {
  AbsoluteFill,
  Audio,
  Img,
  interpolate,
  random,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { C, FONT, FPS } from "../style/theme";
import { Big, Captions, Counter, FilmLook, Flash, Header, MotionBg, Photo, Punch, SlideUp, Tag } from "../style/fx";

// Hechos y fuentes: projects/50cent-parte1/guion.json
// Narración (voz clonada del propietario): projects/50cent-parte1/narracion.json → tools/make_voice.py
import timing from "../../public/audio/voice/timing.json";

type W = { w: string; start: number; end: number };
const ORDER = ["hook", "id", "padre", "madre", "calle", "arresto", "nombre", "jmj", "columbia", "rob", "disparos", "outro"] as const;
const LEAD: Record<string, number> = { hook: 8 }; // frames antes de que hable (por defecto 4)
const TAIL: Record<string, number> = { disparos: 52, outro: 36 }; // frames tras la última palabra (por defecto 6)

const timeline = (() => {
  let t = 0;
  return ORDER.map((id) => {
    const tm = (timing as Record<string, { duration: number; words: W[] }>)[id];
    const lead = LEAD[id] ?? 4;
    const words = tm.words.map((x) => ({
      w: x.w,
      start: t + lead + Math.round(x.start * FPS),
      end: t + lead + Math.round(x.end * FPS),
    }));
    const dur = lead + Math.ceil(tm.duration * FPS) + (TAIL[id] ?? 6);
    const groups: { words: W[]; until: number }[] = [];
    for (let i = 0; i < words.length; i += 3) {
      const next = words[i + 3];
      groups.push({ words: words.slice(i, i + 3), until: next ? next.start : t + dur - 1 });
    }
    // cue("ocho") → frame relativo a la escena en que se dice esa palabra
    const from = t;
    const cue = (w: string) => {
      const hit = words.find((x) => x.w.toLowerCase().includes(w.toLowerCase()));
      return hit ? hit.start - from : 0;
    };
    const out = { id, from, dur, lead, words, groups, cue };
    t += dur;
    return out;
  });
})();

export const totalFrames = timeline[timeline.length - 1].from + timeline[timeline.length - 1].dur + 10;
type SceneProps = { dur: number; cue: (w: string) => number };

/* ---------- Escenas ---------- */

const Hook: React.FC<SceneProps> = ({ dur }) => {
  const f = useCurrentFrame();
  const shake = f < 10 ? (random(`h${f}`) - 0.5) * 30 : 0;
  return (
    <AbsoluteFill style={{ transform: `translate(${shake}px, ${shake / 2}px)` }}>
      <Photo src="media/50_Cent_(Cropped).jpg" dur={dur} bw tint="#7a0010" from={1.25} to={1.1} focusY="25%" />
      <AbsoluteFill style={{ background: "linear-gradient(transparent 40%, #000 92%)" }} />
      <div style={{ position: "absolute", top: 560, width: "100%" }}>
        <Punch>
          <Big size={300} color={C.yellow}>9</Big>
        </Punch>
        <Punch delay={6}>
          <Big size={130}>DISPAROS</Big>
        </Punch>
      </div>
      <BulletHoles count={3} start={2} spread={0.8} />
    </AbsoluteFill>
  );
};

const IdCard: React.FC<SceneProps> = ({ dur }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame: f, fps, config: { damping: 15 } });
  return (
    <AbsoluteFill>
      <MotionBg />
      <div
        style={{
          position: "absolute",
          top: 430,
          left: 90,
          width: 900,
          height: 760,
          background: "#141414",
          border: `6px solid ${C.yellow}`,
          transform: `translateX(${(1 - p) * -1100}px) rotate(${(1 - p) * -8 - 2}deg)`,
          boxShadow: "0 30px 80px rgba(0,0,0,.7)",
        }}
      >
        <div style={{ position: "absolute", left: 40, top: 40, width: 380, height: 500, overflow: "hidden", border: "4px solid #fff" }}>
          <Photo src="media/50_Cent_(Cropped).jpg" dur={dur} bw from={1.0} to={1.08} focusY="20%" />
        </div>
        <div style={{ position: "absolute", left: 460, top: 50, right: 30, fontFamily: FONT, color: C.white }}>
          <div style={{ fontSize: 30, color: C.grey, fontWeight: 800 }}>NOMBRE REAL</div>
          <SlideUp delay={8}>
            <div style={{ fontSize: 50, fontWeight: 900, lineHeight: 1 }}>CURTIS JAMES JACKSON III</div>
          </SlideUp>
          <div style={{ fontSize: 30, color: C.grey, fontWeight: 800, marginTop: 30 }}>NACIMIENTO</div>
          <SlideUp delay={14}>
            <div style={{ fontSize: 52, fontWeight: 900, color: C.yellow }}>06·07·1975</div>
          </SlideUp>
          <div style={{ fontSize: 30, color: C.grey, fontWeight: 800, marginTop: 30 }}>BARRIO</div>
          <SlideUp delay={20}>
            <div style={{ fontSize: 40, fontWeight: 900, lineHeight: 1.05 }}>SOUTH JAMAICA, QUEENS · NY</div>
          </SlideUp>
        </div>
        <div style={{ position: "absolute", left: 40, bottom: 40, right: 40, display: "flex", gap: 8 }}>
          {new Array(40).fill(0).map((_, i) => (
            <div key={i} style={{ flex: random(`bc${i}`) > 0.5 ? 2 : 1, height: 70, background: i % 2 ? "transparent" : "#fff" }} />
          ))}
        </div>
      </div>
    </AbsoluteFill>
  );
};

const Padre: React.FC = () => {
  const f = useCurrentFrame();
  const flick = random(`fl${Math.floor(f / 3)}`) > 0.15 ? 1 : 0.4;
  return (
    <AbsoluteFill>
      <MotionBg tint="#ffffff" />
      <div style={{ position: "absolute", top: 470, width: "100%", display: "flex", justifyContent: "center" }}>
        <Punch>
          <svg width="460" height="560" viewBox="0 0 460 560" style={{ opacity: flick }}>
            <circle cx="230" cy="170" r="120" fill="#1d1d1d" stroke="#fff" strokeWidth="6" strokeDasharray="18 14" />
            <path d="M40 540 C40 360 420 360 420 540 Z" fill="#1d1d1d" stroke="#fff" strokeWidth="6" strokeDasharray="18 14" />
            <text x="230" y="215" textAnchor="middle" fontFamily={FONT} fontWeight={900} fontSize="150" fill={C.yellow}>?</text>
          </svg>
        </Punch>
      </div>
      <div style={{ position: "absolute", top: 1080, width: "100%", textAlign: "center" }}>
        <Punch delay={8}>
          <Tag size={60}>PADRE: DESCONOCIDO</Tag>
        </Punch>
      </div>
    </AbsoluteFill>
  );
};

const Madre: React.FC<SceneProps> = ({ cue }) => {
  const f = useCurrentFrame();
  const glow = 0.6 + Math.sin(f / 3) * 0.2 + random(`m${f}`) * 0.15;
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ background: C.bg }} />
      <AbsoluteFill
        style={{ background: `radial-gradient(circle at 50% 110%, rgba(255,90,0,${glow}) 0%, rgba(140,20,0,.5) 35%, transparent 70%)` }}
      />
      {new Array(30).fill(0).map((_, i) => {
        const x = random(`ex${i}`) * 1080;
        const y = 1920 - ((f * (3 + random(`ev${i}`) * 5) + random(`ey${i}`) * 1900) % 1900);
        return <div key={i} style={{ position: "absolute", left: x + Math.sin(f / 8 + i) * 20, top: y, width: 6, height: 6, borderRadius: 6, background: "#ffb347", opacity: 0.8 }} />;
      })}
      <div style={{ position: "absolute", top: 400, width: "100%" }}>
        <SlideUp>
          <Big size={64} color={C.grey}>SABRINA JACKSON</Big>
        </SlideUp>
        <Punch delay={cue("ocho")}>
          <Big size={420} color={C.yellow} style={{ marginTop: 20 }}>
            <Counter to={8} dur={10} delay={cue("ocho")} />
          </Big>
          <Big size={110}>AÑOS</Big>
        </Punch>
      </div>
    </AbsoluteFill>
  );
};

const Calle: React.FC<SceneProps> = ({ dur, cue }) => {
  const f = useCurrentFrame();
  const steps = [
    { age: "8", label: "ABUELOS" },
    { age: "11", label: "BOXEO" },
    { age: "12", label: "LA CALLE" },
  ];
  const lineP = interpolate(f, [cue("abuelos"), cue("doce")], [0, 1], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill>
      <MotionBg />
      <div style={{ position: "absolute", left: 180, top: 470, width: 10, height: 760 * lineP, background: C.yellow }} />
      {steps.map((s, i) => {
        const d = cue(["abuelos", "once", "doce"][i]) - 2;
        return (
          <div key={i} style={{ position: "absolute", left: 120, top: 440 + i * 280, display: "flex", alignItems: "center", gap: 50 }}>
            <Punch delay={d}>
              <div
                style={{
                  width: 130,
                  height: 130,
                  borderRadius: 130,
                  background: i === 2 ? C.red : C.yellow,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontFamily: FONT,
                  fontWeight: 900,
                  fontSize: 62,
                  color: i === 2 ? "#fff" : "#000",
                }}
              >
                {s.age}
              </div>
            </Punch>
            <SlideUp delay={d + 4}>
              <Big size={96} style={{ textAlign: "left" }}>{s.label}</Big>
            </SlideUp>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

const Arresto: React.FC<SceneProps> = ({ dur, cue }) => {
  const f = useCurrentFrame();
  const bars = interpolate(f, [cue("campamento") - 4, cue("campamento") + 8], [-1920, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill>
      <Photo src="media/50_Cent_(Cropped).jpg" dur={dur} bw from={1.15} to={1.3} focusY="25%" />
      <AbsoluteFill style={{ background: "rgba(0,0,0,.55)" }} />
      <div style={{ position: "absolute", top: 560, width: "100%", textAlign: "center" }}>
        <Punch>
          <Big size={150}>
            <Counter to={29} dur={8} pad={2} />·06·<Counter to={1994} dur={12} />
          </Big>
        </Punch>
        <Punch delay={cue("arrestan")} style={{ marginTop: 40 }}>
          <div
            style={{
              display: "inline-block",
              border: `10px solid ${C.red}`,
              color: C.red,
              fontFamily: FONT,
              fontWeight: 900,
              fontSize: 120,
              padding: "6px 40px",
              transform: "rotate(-8deg)",
              background: "rgba(0,0,0,.3)",
            }}
          >
            ARRESTADO
          </div>
        </Punch>
      </div>
      <div style={{ position: "absolute", inset: 0, transform: `translateY(${bars}px)`, display: "flex", justifyContent: "space-around" }}>
        {new Array(6).fill(0).map((_, i) => (
          <div key={i} style={{ width: 22, opacity: 0.85, height: "100%", background: "linear-gradient(90deg,#333,#bbb,#333)", boxShadow: "6px 0 20px #000" }} />
        ))}
      </div>
    </AbsoluteFill>
  );
};

const Nombre: React.FC<SceneProps> = ({ cue }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const spin = interpolate(f, [0, cue("50")], [0, 1080], { extrapolateRight: "clamp", easing: (t) => 1 - Math.pow(1 - t, 3) });
  const logo = spring({ frame: f - cue("50"), fps, config: { damping: 11 } });
  return (
    <AbsoluteFill>
      <MotionBg />
      <div style={{ position: "absolute", top: 470, width: "100%", display: "flex", justifyContent: "center" }}>
        <div
          style={{
            width: 460,
            height: 460,
            borderRadius: 460,
            background: "radial-gradient(circle at 35% 30%, #fff6a8, #d9b400 60%, #8a6d00)",
            border: "14px solid #b89400",
            transform: `rotateY(${spin}deg) scale(${1 - logo * 0.15})`,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontFamily: FONT,
            fontWeight: 900,
            fontSize: 190,
            color: "#5c4800",
            boxShadow: "0 0 120px rgba(255,229,0,.35)",
          }}
        >
          50¢
        </div>
      </div>
      <div style={{ position: "absolute", top: 1000, width: "100%", transform: `scale(${logo})` }}>
        <Big size={150} color={C.yellow}>50 CENT</Big>
        <div style={{ textAlign: "center", marginTop: 20 }}>
          <Tag bg="#fff">= CAMBIO</Tag>
        </div>
      </div>
    </AbsoluteFill>
  );
};

const JamMasterJay: React.FC<SceneProps> = ({ cue }) => {
  const f = useCurrentFrame();
  const beat = Math.floor(f / 10) % 4;
  return (
    <AbsoluteFill>
      <MotionBg tint="#ffffff" />
      <div style={{ position: "absolute", top: 420, width: "100%" }}>
        <SlideUp>
          <Big size={60} color={C.grey}>1996 · SU MENTOR</Big>
        </SlideUp>
        <Punch delay={4}>
          <Big size={120} style={{ marginTop: 10 }}>JAM MASTER JAY</Big>
        </Punch>
        <div style={{ textAlign: "center", marginTop: 24 }}>
          <Punch delay={10}>
            <Tag>RUN-DMC</Tag>
          </Punch>
        </div>
      </div>
      <div style={{ position: "absolute", top: 900, width: "100%", display: "flex", justifyContent: "center", gap: 30 }}>
        {[1, 2, 3, 4].map((n, i) => (
          <div
            key={n}
            style={{
              width: 170,
              height: 170,
              border: `6px solid ${C.yellow}`,
              background: beat === i ? C.yellow : "transparent",
              color: beat === i ? "#000" : C.yellow,
              fontFamily: FONT,
              fontWeight: 900,
              fontSize: 100,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              opacity: interpolate(f, [12 + i * 3, 18 + i * 3], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
            }}
          >
            {n}
          </div>
        ))}
      </div>
      <div style={{ position: "absolute", top: 1100, width: "100%", textAlign: "center" }}>
        <SlideUp delay={cue("compases")}>
          <Big size={58} color={C.white}>COMPASES · COROS · ESTRUCTURA</Big>
        </SlideUp>
      </div>
    </AbsoluteFill>
  );
};

const Columbia: React.FC<SceneProps> = ({ cue }) => (
  <AbsoluteFill>
    <MotionBg />
    <div style={{ position: "absolute", top: 400, width: "100%" }}>
      <Punch>
        <div style={{ textAlign: "center" }}><Tag size={56}>1999 · COLUMBIA RECORDS</Tag></div>
      </Punch>
      <Punch delay={8}>
        <Big size={380} color={C.yellow} style={{ marginTop: 30 }}>
          <Counter to={36} dur={24} delay={cue("treinta")} />
        </Big>
      </Punch>
      <Big size={100}>CANCIONES</Big>
      <SlideUp delay={cue("semanas")}>
        <Big size={80} color={C.grey} style={{ marginTop: 16 }}>EN 2 SEMANAS</Big>
      </SlideUp>
    </div>
  </AbsoluteFill>
);

const HowToRob: React.FC<SceneProps> = ({ cue }) => {
  const f = useCurrentFrame();
  const rot = f * 6;
  return (
    <AbsoluteFill>
      <MotionBg tint={C.red} />
      <div style={{ position: "absolute", top: 420, width: "100%", display: "flex", justifyContent: "center" }}>
        <Punch>
          <div
            style={{
              width: 620,
              height: 620,
              borderRadius: 620,
              background: "repeating-radial-gradient(circle, #111 0 6px, #1e1e1e 6px 9px)",
              transform: `rotate(${rot}deg)`,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              boxShadow: "0 30px 90px rgba(0,0,0,.8)",
            }}
          >
            <div
              style={{
                width: 250,
                height: 250,
                borderRadius: 250,
                background: C.yellow,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontFamily: FONT,
                fontWeight: 900,
                fontSize: 44,
                color: "#000",
                textAlign: "center",
                lineHeight: 1,
              }}
            >
              HOW TO
              <br />
              ROB
            </div>
          </div>
        </Punch>
      </div>
      <div style={{ position: "absolute", top: 1100, width: "100%", textAlign: "center" }}>
        <SlideUp delay={cue("revienta")}>
          <Big size={86}>ÉXITO UNDERGROUND</Big>
        </SlideUp>
      </div>
    </AbsoluteFill>
  );
};

/** Agujeros de bala que aparecen uno a uno. */
const BulletHoles: React.FC<{ count: number; start: number; every?: number; spread?: number }> = ({ count, start, every = 5, spread = 1 }) => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill>
      {new Array(count).fill(0).map((_, i) => {
        if (f < start + i * every) return null;
        const x = 540 + (random(`bx${i}`) - 0.5) * 860 * spread;
        const y = 900 + (random(`by${i}`) - 0.5) * 900 * spread;
        return (
          <svg key={i} width="260" height="260" viewBox="-130 -130 260 260" style={{ position: "absolute", left: x - 130, top: y - 130 }}>
            {new Array(9).fill(0).map((__, k) => {
              const a = random(`ba${i}${k}`) * Math.PI * 2;
              const l = 50 + random(`bl${i}${k}`) * 80;
              return <line key={k} x1={0} y1={0} x2={Math.cos(a) * l} y2={Math.sin(a) * l} stroke="rgba(255,255,255,.8)" strokeWidth="3" />;
            })}
            <circle r="26" fill="#000" stroke="#ddd" strokeWidth="5" />
            <circle r="12" fill="#000" />
          </svg>
        );
      })}
    </AbsoluteFill>
  );
};

const Disparos: React.FC<SceneProps> = ({ cue }) => {
  const f = useCurrentFrame();
  const shotsAt = cue("nueve");
  const n = Math.max(0, Math.min(9, Math.floor((f - shotsAt) / 4) + 1));
  const shake = f >= shotsAt && f < shotsAt + 40 ? (random(`d${f}`) - 0.5) * 36 : 0;
  return (
    <AbsoluteFill style={{ transform: `translate(${shake}px,${-shake / 2}px)` }}>
      <AbsoluteFill style={{ background: "#000" }} />
      <div style={{ position: "absolute", top: 400, width: "100%" }}>
        <SlideUp>
          <Big size={80} color={C.grey}>24 DE MAYO</Big>
        </SlideUp>
        <Punch delay={6}>
          <Big size={300} color={C.white}>2000</Big>
        </Punch>
      </div>
      {f >= shotsAt && (
        <div style={{ position: "absolute", top: 930, width: "100%" }}>
          <Big size={150} color={C.red}>
            {n} {n === 1 ? "BALA" : "BALAS"}
          </Big>
        </div>
      )}
      <BulletHoles count={9} start={shotsAt} every={4} />
      {new Array(9).fill(0).map((_, i) => (
        <Flash key={i} at={shotsAt + i * 4} color={i % 2 ? "#fff" : C.red} len={3} />
      ))}
    </AbsoluteFill>
  );
};

const Outro: React.FC<SceneProps> = ({ dur }) => {
  const f = useCurrentFrame();
  const pulse = 1 + Math.sin(f / 5) * 0.04;
  return (
    <AbsoluteFill>
      <Photo src="media/50_Cent_(2024).jpg" dur={dur} bw tint="#3a2f00" from={1.05} to={1.2} focusY="25%" />
      <AbsoluteFill style={{ background: "linear-gradient(rgba(0,0,0,.35), rgba(0,0,0,.92) 70%)" }} />
      <div style={{ position: "absolute", top: 420, width: "100%" }}>
        <Punch>
          <Big size={90} color={C.yellow}>PARTE 2</Big>
        </Punch>
        <Punch delay={6}>
          <Big size={140}>LOS 9 DISPAROS</Big>
        </Punch>
        <div style={{ textAlign: "center", marginTop: 50, transform: `scale(${pulse})` }}>
          <Punch delay={14}>
            <Tag size={64}>COMENTA “50”</Tag>
          </Punch>
        </div>
      </div>
    </AbsoluteFill>
  );
};

const RENDER: Record<string, React.FC<SceneProps>> = {
  hook: Hook,
  id: IdCard,
  padre: Padre,
  madre: Madre,
  calle: Calle,
  arresto: Arresto,
  nombre: Nombre,
  jmj: JamMasterJay,
  columbia: Columbia,
  rob: HowToRob,
  disparos: Disparos,
  outro: Outro,
};

/** Zoom punch en cada corte: la escena entra a 1.12 y se asienta. */
const SceneWrap: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame: f, fps, config: { damping: 18, stiffness: 200 } });
  return <AbsoluteFill style={{ transform: `scale(${interpolate(p, [0, 1], [1.12, 1])})` }}>{children}</AbsoluteFill>;
};

export const FiftyCentParte1: React.FC = () => {
  const allGroups = timeline.flatMap((s) => s.groups);
  const shotScene = timeline.find((s) => s.id === "disparos")!;
  const shotsAt = shotScene.from + shotScene.cue("nueve");
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      <Audio src={staticFile("audio/beat.wav")} volume={0.2} />
      {timeline.map((s, i) => {
        const Comp = RENDER[s.id];
        return (
          <React.Fragment key={s.id}>
            <Sequence from={s.from} durationInFrames={s.dur}>
              <SceneWrap>
                <Comp dur={s.dur} cue={s.cue} />
              </SceneWrap>
            </Sequence>
            <Sequence from={s.from + s.lead} durationInFrames={s.dur}>
              <Audio src={staticFile(`audio/voice/${s.id}.mp3`)} volume={1} />
            </Sequence>
            {i > 0 && (
              <Sequence from={Math.max(0, s.from - 8)} durationInFrames={30}>
                <Audio src={staticFile("audio/whoosh.wav")} volume={0.3} />
              </Sequence>
            )}
          </React.Fragment>
        );
      })}
      <Sequence from={0} durationInFrames={40}>
        <Audio src={staticFile("audio/impact.wav")} volume={0.9} />
      </Sequence>
      {new Array(3).fill(0).map((_, i) => (
        <Sequence key={`h${i}`} from={2 + i * 5} durationInFrames={20}>
          <Audio src={staticFile("audio/shot.wav")} volume={0.6} />
        </Sequence>
      ))}
      {new Array(9).fill(0).map((_, i) => (
        <Sequence key={`s${i}`} from={shotsAt + i * 4} durationInFrames={20}>
          <Audio src={staticFile("audio/shot.wav")} volume={0.75} />
        </Sequence>
      ))}
      {timeline.slice(1).map((s) => (
        <Flash key={`f${s.id}`} at={s.from} len={5} />
      ))}
      <Header />
      <Captions groups={allGroups} />
      <FilmLook />
    </AbsoluteFill>
  );
};

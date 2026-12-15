// Estilo YOVNGFELO (config/factory.yaml de la rama de la fábrica):
// 1080x1920 · 30 fps · Montserrat ExtraBold · subtítulos blancos con resaltado amarillo,
// contorno 6, 3 palabras por subtítulo, margen inferior 520 px, zoom punch 1.12, gancho 2.5 s.
import { continueRender, delayRender, staticFile } from "remotion";

export const W = 1080;
export const H = 1920;
export const FPS = 30;

export const C = {
  bg: "#0a0a0a",
  white: "#ffffff",
  yellow: "#FFE500",
  red: "#E3192B",
  grey: "#8a8a8a",
};

export const FONT = "Montserrat";
export const SUB = {
  size: 92,
  outline: 6,
  marginBottom: 520,
  wordsPerCaption: 3,
};
export const ZOOM_PUNCH = 1.12;

const handle = delayRender("fuentes");
Promise.all(
  [
    ["Montserrat-ExtraBold.otf", "800"],
    ["Montserrat-Black.otf", "900"],
  ].map(([file, weight]) => {
    const f = new FontFace(FONT, `url(${staticFile(`fonts/${file}`)})`, { weight });
    return f.load().then((loaded) => document.fonts.add(loaded));
  })
)
  .then(() => continueRender(handle))
  .catch((e) => {
    console.error(e);
    continueRender(handle);
  });

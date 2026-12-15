import React from "react";
import { Composition } from "remotion";
import { FiftyCentParte1, totalFrames } from "./fiftycent/FiftyCentParte1";
import { FPS, W, H } from "./style/theme";

export const RemotionRoot: React.FC = () => (
  <Composition
    id="FiftyCentParte1"
    component={FiftyCentParte1}
    durationInFrames={totalFrames}
    fps={FPS}
    width={W}
    height={H}
  />
);

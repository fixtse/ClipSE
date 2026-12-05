import React from "react";
import { OffthreadVideo } from "remotion";

export type Card = {
  /** Card box as fractions of the 1920x1080 frame */
  x: number;
  y: number;
  w: number;
  h: number;
  radius: number;
  /** Camera crop inside the card (measured per video by `pipeline/tools/facecard.py`) */
  faceX: number;
  top: number;
  zoom: number;
};

export const CAM_AR = 16 / 9;

/** Camera video cropped into a `(bw x bh)` px box keeping the speaker centred at `faceX`. */
export const CameraCrop: React.FC<{
  src: string;
  bw: number;
  bh: number;
  card: Pick<Card, "faceX" | "top" | "zoom">;
  muted?: boolean;
}> = ({ src, bw, bh, card, muted }) => {
  const vh = bh * card.zoom;
  const vw = vh * CAM_AR;
  let left = bw / 2 - card.faceX * vw;
  left = Math.min(0, Math.max(bw - vw, left));
  const top = -card.top * vh;
  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden" }}>
      <OffthreadVideo src={src} muted={muted} style={{ position: "absolute", left, top, width: vw, height: vh }} />
    </div>
  );
};

/** Current frame's face framing (including `faceKeys` interpolation), shared with full-frame PiP components. */
export const FaceContext = React.createContext<Card | null>(null);

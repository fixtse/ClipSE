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

/**
 * The camera video the current composition plays (the live preview cuts it from the whole recording), so graphics
 * that show the speaker (picture-in-picture) use the same picture. Null outside `Main`.
 */
export const CameraVideoContext = React.createContext<((style: React.CSSProperties) => React.ReactNode) | null>(null);

/** Camera video cropped into a `(bw x bh)` px box keeping the speaker centred at `faceX`. */
export const CameraCrop: React.FC<{
  src: string;
  bw: number;
  bh: number;
  card: Pick<Card, "faceX" | "top" | "zoom">;
  muted?: boolean;
}> = ({ src, bw, bh, card, muted }) => {
  const video = React.useContext(CameraVideoContext);
  const vh = bh * card.zoom;
  const vw = vh * CAM_AR;
  let left = bw / 2 - card.faceX * vw;
  left = Math.min(0, Math.max(bw - vw, left));
  const top = -card.top * vh;
  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden" }}>
      {video ? (
        video({ position: "absolute", left, top, width: vw, height: vh })
      ) : (
        <OffthreadVideo src={src} muted={muted} style={{ position: "absolute", left, top, width: vw, height: vh }} />
      )}
    </div>
  );
};

/** Current frame's face framing (including `faceKeys` interpolation), shared with full-frame PiP components. */
export const FaceContext = React.createContext<Card | null>(null);

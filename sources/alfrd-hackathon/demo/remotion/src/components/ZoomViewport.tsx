import React from "react";
import { spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { ZoomTarget } from "../types";

interface ZoomViewportProps {
  zoomTargets: ZoomTarget[];
  children: React.ReactNode;
}

export const ZoomViewport: React.FC<ZoomViewportProps> = ({
  zoomTargets,
  children,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  let activeWeight = 0;
  let targetScale = 1.45;
  let targetX = 0.5;
  let targetY = 0.5;

  for (const target of zoomTargets) {
    const holdFrames = target.holdFrames ?? 150;
    const zoomIn = spring({
      frame: frame - target.frame,
      fps,
      config: { damping: 200, stiffness: 120 },
      durationInFrames: 36,
    });
    const zoomOut = spring({
      frame: frame - (target.frame + holdFrames),
      fps,
      config: { damping: 200, stiffness: 120 },
      durationInFrames: 36,
    });
    const weight = Math.max(0, Math.min(1, zoomIn - zoomOut));
    if (weight > activeWeight) {
      activeWeight = weight;
      targetScale = target.scale ?? 1.45;
      targetX = target.x;
      targetY = target.y;
    }
  }

  const currentScale = 1 + (targetScale - 1) * activeWeight;
  const maxTranslatePct =
    currentScale > 1 ? 50 * (1 - 1 / currentScale) : 0;

  const rawTx = (0.5 - targetX) * 100 * activeWeight;
  const rawTy = (0.5 - targetY) * 100 * activeWeight;

  const tx = Math.max(-maxTranslatePct, Math.min(maxTranslatePct, rawTx));
  const ty = Math.max(-maxTranslatePct, Math.min(maxTranslatePct, rawTy));

  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        overflow: "hidden",
        position: "relative",
      }}
    >
      <div
        style={{
          width: "100%",
          height: "100%",
          transformOrigin: "50% 50%",
          transform: `scale(${currentScale.toFixed(4)}) translate(${tx.toFixed(3)}%, ${ty.toFixed(3)}%)`,
          willChange: "transform",
        }}
      >
        {children}
      </div>
    </div>
  );
};

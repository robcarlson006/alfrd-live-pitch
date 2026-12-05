import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { FINOPS_TOKENS } from "../theme";

interface CalloutBadgeProps {
  badge: string;
  title?: string;
}

export const CalloutBadge: React.FC<CalloutBadgeProps> = ({ badge, title }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const entrance = spring({
    frame,
    fps,
    config: { damping: 200, stiffness: 160 },
    durationInFrames: 24,
  });

  const translateY = interpolate(entrance, [0, 1], [-10, 0]);
  const opacity = interpolate(entrance, [0, 1], [0, 1]);

  if (!badge) return null;

  return (
    <div
      style={{
        position: "absolute",
        top: 28,
        left: 36,
        zIndex: 25,
        display: "flex",
        alignItems: "center",
        gap: 10,
        backgroundColor: FINOPS_TOKENS.bgSurface,
        border: `1px solid ${FINOPS_TOKENS.borderHairline}`,
        borderRadius: 8,
        padding: "8px 14px",
        boxShadow: "0 4px 16px rgba(17, 24, 39, 0.06)",
        transform: `translateY(${translateY.toFixed(2)}px)`,
        opacity,
      }}
    >
      <span
        style={{
          width: 8,
          height: 8,
          borderRadius: "50%",
          backgroundColor: FINOPS_TOKENS.accentEmerald,
          flexShrink: 0,
        }}
      />
      <span
        style={{
          fontFamily: FINOPS_TOKENS.fontMono,
          fontSize: 13,
          fontWeight: 600,
          letterSpacing: "0.04em",
          color: FINOPS_TOKENS.inkPrimary,
          textTransform: "uppercase",
        }}
      >
        {badge}
      </span>
      {title ? (
        <>
          <span
            style={{
              width: 1,
              height: 14,
              backgroundColor: FINOPS_TOKENS.borderHairline,
            }}
          />
          <span
            style={{
              fontFamily: FINOPS_TOKENS.fontSans,
              fontSize: 13,
              fontWeight: 500,
              color: FINOPS_TOKENS.inkSecondary,
            }}
          >
            {title}
          </span>
        </>
      ) : null}
    </div>
  );
};

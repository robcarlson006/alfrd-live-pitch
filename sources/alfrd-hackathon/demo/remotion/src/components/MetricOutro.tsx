import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { FINOPS_TOKENS } from "../theme";
import type { MetricItem } from "../types";

interface MetricOutroProps {
  brand: string;
  subtitle: string;
  metrics: MetricItem[];
}

const DEFAULT_METRICS: MetricItem[] = [
  {
    label: "Zero LLM Math",
    value: "Decimal",
    detail: "Exact penny ledger arithmetic",
  },
  {
    label: "Trust Shield",
    value: "100%",
    detail: "Deterministic policy enforcement",
  },
  {
    label: "ASSURE Voice",
    value: "Live",
    detail: "Real-time CFO voice briefing",
  },
  {
    label: "302+ Tests",
    value: "Verified",
    detail: "End-to-end close suite passing",
  },
];

export const MetricOutro: React.FC<MetricOutroProps> = ({
  brand,
  subtitle,
  metrics,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const items = metrics.length > 0 ? metrics : DEFAULT_METRICS;

  const headerProgress = spring({
    frame,
    fps,
    config: { damping: 200, stiffness: 140 },
    durationInFrames: 28,
  });

  const payoffProgress = spring({
    frame: frame - 32,
    fps,
    config: { damping: 200, stiffness: 120 },
    durationInFrames: 30,
  });

  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        backgroundColor: FINOPS_TOKENS.bgCanvas,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: "64px 96px",
        boxSizing: "border-box",
        fontFamily: FINOPS_TOKENS.fontSans,
      }}
    >
      {/* Top Brand Pill */}
      <div
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 10,
          padding: "7px 16px",
          borderRadius: 999,
          backgroundColor: FINOPS_TOKENS.accentEmeraldBg,
          border: "1px solid #99F6E4",
          marginBottom: 24,
          opacity: headerProgress,
          transform: `translateY(${interpolate(headerProgress, [0, 1], [12, 0])}px)`,
        }}
      >
        <span
          style={{
            width: 8,
            height: 8,
            borderRadius: "50%",
            backgroundColor: FINOPS_TOKENS.accentEmerald,
          }}
        />
        <span
          style={{
            fontFamily: FINOPS_TOKENS.fontMono,
            fontSize: 13,
            fontWeight: 600,
            letterSpacing: "0.08em",
            textTransform: "uppercase",
            color: FINOPS_TOKENS.accentEmeraldDark,
          }}
        >
          {brand} · CloseOS
        </span>
      </div>

      {/* Payoff Headline */}
      <h1
        style={{
          margin: 0,
          fontSize: 54,
          fontWeight: 700,
          letterSpacing: "-0.025em",
          color: FINOPS_TOKENS.inkPrimary,
          textAlign: "center",
          lineHeight: 1.15,
          maxWidth: 1120,
          opacity: payoffProgress,
          transform: `translateY(${interpolate(payoffProgress, [0, 1], [16, 0])}px)`,
        }}
      >
        {subtitle || "The agent did the work. Fiona countersigned it."}
      </h1>

      <p
        style={{
          marginTop: 14,
          marginBottom: 48,
          fontSize: 20,
          fontWeight: 400,
          color: FINOPS_TOKENS.inkSecondary,
          textAlign: "center",
          opacity: payoffProgress,
        }}
      >
        Zero LLM Math · Trust Shield · ASSURE Voice · 302+ Tests
      </p>

      {/* 4 Institutional Proof Cards */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(4, minmax(0, 1fr))",
          gap: 20,
          width: "100%",
          maxWidth: 1440,
        }}
      >
        {items.slice(0, 4).map((item, idx) => {
          const cardProgress = spring({
            frame: frame - (16 + idx * 8),
            fps,
            config: { damping: 200, stiffness: 140 },
            durationInFrames: 28,
          });

          return (
            <div
              key={item.label}
              style={{
                backgroundColor: FINOPS_TOKENS.bgSurface,
                border: `1px solid ${FINOPS_TOKENS.borderHairline}`,
                borderRadius: 10,
                padding: "28px 26px",
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                gap: 12,
                boxShadow: "0 4px 16px rgba(17, 24, 39, 0.04)",
                opacity: cardProgress,
                transform: `translateY(${interpolate(cardProgress, [0, 1], [18, 0])}px)`,
              }}
            >
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                }}
              >
                <span
                  style={{
                    fontFamily: FINOPS_TOKENS.fontMono,
                    fontSize: 12,
                    fontWeight: 600,
                    textTransform: "uppercase",
                    letterSpacing: "0.06em",
                    color: FINOPS_TOKENS.inkMuted,
                  }}
                >
                  {item.label}
                </span>
                <span
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: "50%",
                    backgroundColor: FINOPS_TOKENS.accentEmerald,
                  }}
                />
              </div>

              <div
                style={{
                  fontFamily: FINOPS_TOKENS.fontMono,
                  fontSize: 34,
                  fontWeight: 700,
                  letterSpacing: "-0.02em",
                  color: FINOPS_TOKENS.inkPrimary,
                  fontVariantNumeric: "tabular-nums",
                }}
              >
                {item.value}
              </div>

              {item.detail ? (
                <div
                  style={{
                    fontSize: 14,
                    lineHeight: 1.45,
                    color: FINOPS_TOKENS.inkSecondary,
                  }}
                >
                  {item.detail}
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
    </div>
  );
};

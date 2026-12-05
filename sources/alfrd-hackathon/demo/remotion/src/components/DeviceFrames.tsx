import React from "react";
import { FINOPS_TOKENS } from "../theme";

interface BrowserFrameProps {
  url?: string;
  title?: string;
  children: React.ReactNode;
}

export const BrowserFrame: React.FC<BrowserFrameProps> = ({
  url = "app.countersign.finance/close/q2",
  title,
  children,
}) => {
  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        flexDirection: "column",
        backgroundColor: FINOPS_TOKENS.bgSurface,
        border: `1px solid ${FINOPS_TOKENS.borderStrong}`,
        borderRadius: 12,
        overflow: "hidden",
        boxShadow:
          "0 20px 50px rgba(17, 24, 39, 0.08), 0 4px 12px rgba(17, 24, 39, 0.04)",
      }}
    >
      {/* macOS Institutional Light/Slate Chrome */}
      <div
        style={{
          height: 44,
          backgroundColor: FINOPS_TOKENS.bgCanvas,
          borderBottom: `1px solid ${FINOPS_TOKENS.borderHairline}`,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0 16px",
          flexShrink: 0,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8, width: 96 }}>
          <span
            style={{
              width: 11,
              height: 11,
              borderRadius: "50%",
              backgroundColor: "#CBD5E1",
              border: "1px solid #94A3B8",
            }}
          />
          <span
            style={{
              width: 11,
              height: 11,
              borderRadius: "50%",
              backgroundColor: "#CBD5E1",
              border: "1px solid #94A3B8",
            }}
          />
          <span
            style={{
              width: 11,
              height: 11,
              borderRadius: "50%",
              backgroundColor: "#CBD5E1",
              border: "1px solid #94A3B8",
            }}
          />
        </div>

        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            backgroundColor: FINOPS_TOKENS.bgSurface,
            border: `1px solid ${FINOPS_TOKENS.borderHairline}`,
            borderRadius: 6,
            padding: "4px 14px",
            minWidth: 340,
            justifyContent: "center",
          }}
        >
          <span
            style={{
              width: 7,
              height: 7,
              borderRadius: "50%",
              backgroundColor: FINOPS_TOKENS.accentEmerald,
            }}
          />
          <span
            style={{
              fontFamily: FINOPS_TOKENS.fontMono,
              fontSize: 12,
              color: FINOPS_TOKENS.inkSecondary,
              letterSpacing: "-0.01em",
            }}
          >
            {url}
          </span>
        </div>

        <div
          style={{
            width: 96,
            textAlign: "right",
            fontFamily: FINOPS_TOKENS.fontSans,
            fontSize: 11,
            fontWeight: 600,
            color: FINOPS_TOKENS.inkMuted,
            textTransform: "uppercase",
            letterSpacing: "0.05em",
          }}
        >
          {title ? "CloseOS" : ""}
        </div>
      </div>

      {/* Browser Viewport */}
      <div
        style={{
          flex: 1,
          position: "relative",
          backgroundColor: FINOPS_TOKENS.bgCanvas,
          overflow: "hidden",
        }}
      >
        {children}
      </div>
    </div>
  );
};

interface IPhoneFrameProps {
  children: React.ReactNode;
}

export const IPhoneFrame: React.FC<IPhoneFrameProps> = ({ children }) => {
  return (
    <div
      style={{
        height: "100%",
        aspectRatio: "9 / 19.5",
        maxHeight: "100%",
        backgroundColor: "#111827",
        borderRadius: 46,
        padding: 12,
        border: "2px solid #334155",
        boxShadow:
          "0 24px 60px rgba(15, 23, 42, 0.22), 0 4px 16px rgba(15, 23, 42, 0.10)",
        display: "flex",
        flexDirection: "column",
        position: "relative",
        boxSizing: "border-box",
      }}
    >
      {/* Inner Screen */}
      <div
        style={{
          flex: 1,
          width: "100%",
          backgroundColor: FINOPS_TOKENS.bgSurface,
          borderRadius: 36,
          overflow: "hidden",
          position: "relative",
          display: "flex",
          flexDirection: "column",
        }}
      >
        {/* Dynamic Island */}
        <div
          style={{
            position: "absolute",
            top: 12,
            left: "50%",
            transform: "translateX(-50%)",
            width: 108,
            height: 28,
            backgroundColor: "#090D16",
            borderRadius: 999,
            zIndex: 20,
            display: "flex",
            alignItems: "center",
            justifyContent: "flex-end",
            paddingRight: 10,
            boxSizing: "border-box",
          }}
        >
          <span
            style={{
              width: 9,
              height: 9,
              borderRadius: "50%",
              backgroundColor: "#1E293B",
              border: "1px solid #334155",
            }}
          />
        </div>

        {/* Screen Content */}
        <div style={{ flex: 1, position: "relative", overflow: "hidden" }}>
          {children}
        </div>

        {/* Home Indicator */}
        <div
          style={{
            position: "absolute",
            bottom: 8,
            left: "50%",
            transform: "translateX(-50%)",
            width: 116,
            height: 4,
            borderRadius: 999,
            backgroundColor: "rgba(17, 24, 39, 0.28)",
            zIndex: 20,
          }}
        />
      </div>
    </div>
  );
};

interface SplitShowcaseProps {
  desktop: React.ReactNode;
  mobile: React.ReactNode;
}

export const SplitShowcase: React.FC<SplitShowcaseProps> = ({
  desktop,
  mobile,
}) => {
  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 28,
        boxSizing: "border-box",
      }}
    >
      {/* 68% Desktop */}
      <div
        style={{
          flex: "0 0 68%",
          height: "100%",
          minWidth: 0,
        }}
      >
        <BrowserFrame url="app.countersign.finance/voice/assure" title="Talk to CloseOS">
          {desktop}
        </BrowserFrame>
      </div>

      {/* 32% iPhone */}
      <div
        style={{
          flex: "1 1 32%",
          height: "100%",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          minWidth: 0,
        }}
      >
        <IPhoneFrame>{mobile}</IPhoneFrame>
      </div>
    </div>
  );
};

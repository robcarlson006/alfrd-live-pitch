import React from "react";
import { AbsoluteFill, Audio, OffthreadVideo, staticFile } from "remotion";
import { TransitionSeries, linearTiming } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { CalloutBadge } from "./components/CalloutBadge";
import {
  BrowserFrame,
  IPhoneFrame,
  SplitShowcase,
} from "./components/DeviceFrames";
import { MetricOutro } from "./components/MetricOutro";
import { SyncedCaptions } from "./components/SyncedCaptions";
import { ZoomViewport } from "./components/ZoomViewport";
import { FINOPS_TOKENS, TRANSITION_DURATION_FRAMES } from "./theme";
import type { CloseOSDemoProps, DemoManifest, DemoScene } from "./types";

const resolveBuildAsset = (relativePath: string): string => {
  const cleaned = relativePath.replace(/^\/+/, "");
  return staticFile(`build/${cleaned}`);
};

const PlaceholderSurface: React.FC<{
  label: string;
  title: string;
  compact?: boolean;
}> = ({ label, title, compact = false }) => {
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
        padding: compact ? 24 : 48,
        boxSizing: "border-box",
        textAlign: "center",
      }}
    >
      <div
        style={{
          fontFamily: FINOPS_TOKENS.fontMono,
          fontSize: compact ? 11 : 13,
          fontWeight: 600,
          letterSpacing: "0.06em",
          textTransform: "uppercase",
          color: FINOPS_TOKENS.accentEmerald,
          backgroundColor: FINOPS_TOKENS.accentEmeraldBg,
          border: "1px solid #99F6E4",
          borderRadius: 999,
          padding: "5px 12px",
          marginBottom: 14,
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontFamily: FINOPS_TOKENS.fontSans,
          fontSize: compact ? 18 : 28,
          fontWeight: 600,
          color: FINOPS_TOKENS.inkPrimary,
          letterSpacing: "-0.02em",
        }}
      >
        {title}
      </div>
      <div
        style={{
          marginTop: 8,
          fontFamily: FINOPS_TOKENS.fontMono,
          fontSize: compact ? 11 : 13,
          color: FINOPS_TOKENS.inkMuted,
        }}
      >
        Awaiting capture asset in public/build/
      </div>
    </div>
  );
};

const VideoOrPlaceholder: React.FC<{
  videoPath: string | null;
  label: string;
  title: string;
  compact?: boolean;
}> = ({ videoPath, label, title, compact }) => {
  if (!videoPath) {
    return (
      <PlaceholderSurface label={label} title={title} compact={compact} />
    );
  }

  return (
    <OffthreadVideo
      src={resolveBuildAsset(videoPath)}
      style={{
        width: "100%",
        height: "100%",
        objectFit: "cover",
        display: "block",
      }}
    />
  );
};

const SceneCanvas: React.FC<{
  scene: DemoScene;
  manifest: DemoManifest;
}> = ({ scene, manifest }) => {
  if (scene.layout === "card") {
    return (
      <AbsoluteFill style={{ backgroundColor: FINOPS_TOKENS.bgCanvas }}>
        <MetricOutro
          brand={manifest.brand}
          subtitle={manifest.subtitle}
          metrics={scene.metrics}
        />
        {scene.audioPath ? (
          <Audio src={resolveBuildAsset(scene.audioPath)} />
        ) : null}
      </AbsoluteFill>
    );
  }

  return (
    <AbsoluteFill
      style={{
        backgroundColor: FINOPS_TOKENS.bgCanvas,
        padding: "84px 48px 56px 48px",
        boxSizing: "border-box",
      }}
    >
      <CalloutBadge badge={scene.badge} title={scene.title} />

      <div style={{ width: "100%", height: "100%" }}>
        {scene.layout === "web" ? (
          <BrowserFrame title={scene.title}>
            <ZoomViewport zoomTargets={scene.zoomTargets}>
              <VideoOrPlaceholder
                videoPath={scene.webVideoPath}
                label="Web Capture"
                title={scene.title}
              />
            </ZoomViewport>
          </BrowserFrame>
        ) : null}

        {scene.layout === "ios" ? (
          <div
            style={{
              width: "100%",
              height: "100%",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <IPhoneFrame>
              <ZoomViewport zoomTargets={scene.zoomTargets}>
                <VideoOrPlaceholder
                  videoPath={scene.iosVideoPath}
                  label="iOS Capture"
                  title={scene.title}
                  compact
                />
              </ZoomViewport>
            </IPhoneFrame>
          </div>
        ) : null}

        {scene.layout === "split" ? (
          <SplitShowcase
            desktop={
              <ZoomViewport zoomTargets={scene.zoomTargets}>
                <VideoOrPlaceholder
                  videoPath={scene.webVideoPath}
                  label="Talk to CloseOS · Web"
                  title={scene.title}
                />
              </ZoomViewport>
            }
            mobile={
              <VideoOrPlaceholder
                videoPath={scene.iosVideoPath}
                label="ASSURE Voice · iOS"
                title={scene.title}
                compact
              />
            }
          />
        ) : null}
      </div>

      <SyncedCaptions captions={scene.captions} />

      {scene.audioPath ? (
        <Audio src={resolveBuildAsset(scene.audioPath)} />
      ) : null}
    </AbsoluteFill>
  );
};

export const CloseOSDemo: React.FC<CloseOSDemoProps> = ({ manifest }) => {
  return (
    <AbsoluteFill style={{ backgroundColor: FINOPS_TOKENS.bgCanvas }}>
      <TransitionSeries>
        {manifest.scenes.map((scene, index) => {
          const isLast = index === manifest.scenes.length - 1;
          return (
            <React.Fragment key={scene.id}>
              <TransitionSeries.Sequence durationInFrames={scene.durationInFrames}>
                <SceneCanvas scene={scene} manifest={manifest} />
              </TransitionSeries.Sequence>
              {!isLast ? (
                <TransitionSeries.Transition
                  presentation={fade()}
                  timing={linearTiming({
                    durationInFrames: TRANSITION_DURATION_FRAMES,
                  })}
                />
              ) : null}
            </React.Fragment>
          );
        })}
      </TransitionSeries>
    </AbsoluteFill>
  );
};

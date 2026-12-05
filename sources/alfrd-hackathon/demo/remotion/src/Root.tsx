import React from "react";
import { Composition, staticFile, type CalculateMetadataFunction } from "remotion";
import { CloseOSDemo } from "./CloseOSDemo";
import { defaultManifest } from "./defaultManifest";
import { TRANSITION_DURATION_FRAMES } from "./theme";
import type { CloseOSDemoProps, DemoManifest } from "./types";

const computeTotalFrames = (manifest: DemoManifest): number => {
  if (manifest.scenes.length === 0) {
    return manifest.totalDurationInFrames || 60;
  }
  const sum = manifest.scenes.reduce(
    (acc, scene) => acc + scene.durationInFrames,
    0
  );
  const overlap = Math.max(0, manifest.scenes.length - 1) * TRANSITION_DURATION_FRAMES;
  return Math.max(1, sum - overlap);
};

export const calculateDemoMetadata: CalculateMetadataFunction<
  CloseOSDemoProps
> = async ({ props }) => {
  let manifest: DemoManifest = props.manifest ?? defaultManifest;

  try {
    const response = await fetch(staticFile("build/manifest.json"));
    if (response.ok) {
      const parsed = (await response.json()) as DemoManifest;
      if (parsed && Array.isArray(parsed.scenes) && parsed.scenes.length > 0) {
        manifest = parsed;
      }
    }
  } catch {
    // Clean fallback to defaultManifest before first capture
  }

  return {
    fps: manifest.fps || 60,
    width: manifest.width || 1920,
    height: manifest.height || 1080,
    durationInFrames: computeTotalFrames(manifest),
    props: {
      manifest,
    },
  };
};

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="CloseOSDemo"
      component={CloseOSDemo}
      durationInFrames={computeTotalFrames(defaultManifest)}
      fps={defaultManifest.fps}
      width={defaultManifest.width}
      height={defaultManifest.height}
      defaultProps={{ manifest: defaultManifest }}
      calculateMetadata={calculateDemoMetadata}
    />
  );
};

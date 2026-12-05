export type SceneLayout = "web" | "ios" | "split" | "card";

export type CaptionSpeaker = "narrator" | "fiona" | "assure";

export interface CaptionWord {
  text: string;
  startMs: number;
  endMs: number;
  speaker?: CaptionSpeaker;
}

export interface ZoomTarget {
  frame: number;
  x: number;
  y: number;
  scale?: number;
  holdFrames?: number;
}

export interface MetricItem {
  label: string;
  value: string;
  detail?: string;
}

export interface DemoScene {
  id: string;
  layout: SceneLayout;
  title: string;
  badge: string;
  durationInFrames: number;
  audioPath: string | null;
  webVideoPath: string | null;
  iosVideoPath: string | null;
  captions: CaptionWord[];
  zoomTargets: ZoomTarget[];
  metrics: MetricItem[];
}

export interface DemoManifest {
  fps: number;
  width: number;
  height: number;
  brand: string;
  subtitle: string;
  totalDurationInFrames: number;
  scenes: DemoScene[];
}

export type CloseOSDemoProps = {
  manifest: DemoManifest;
  [key: string]: unknown;
};

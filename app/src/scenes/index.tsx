import type { ComponentType } from 'react';
import type { Dataset } from '../../shared/schema.ts';
import { HookPain } from './HookPain.tsx';
import { CloseosIntro } from './CloseosIntro.tsx';
import { Q2Calibration } from './Q2Calibration.tsx';
import { Q3Reconciliation } from './Q3Reconciliation.tsx';
import { ThisWeekChase } from './ThisWeekChase.tsx';
import { TrustShield } from './TrustShield.tsx';
import { PqcSeal } from './PqcSeal.tsx';
import { PocketFd } from './PocketFd.tsx';
import { PracticeTriage } from './PracticeTriage.tsx';
import { AssureEcosystem } from './AssureEcosystem.tsx';
import { CloseMicDrop } from './CloseMicDrop.tsx';
import { LiveDemo } from './LiveDemo.tsx';
import './closeos.css';
import './scenes.css';

/** `stage` = how many of the slide's points have been said so far, so each scene builds with the speaker. */
export type SceneProps = {
  stage: number;
  motion: boolean;
  /** The text of the points said so far, in the order they were said (figures already looked up). Lets a scene follow
   *  the script as it changes: match on what the point says, not on its position. */
  points?: string[];
  /** How many points the slide has in all. */
  total?: number;
  /** The clean datasets, so a scene can draw real figures with `lookup` instead of typing them. */
  datasets?: Record<string, Dataset>;
};

/**
 * Bespoke animated scenes, keyed by the locked spine slide ids. They sit on the right of the slide while its own title
 * and points stay on the left, so docs/script/spine.yaml needs no change. A slide id that isn't here has no scene.
 * Each scene builds one beat per point said (`stage`, at most four: the schema's bullet limit); its file header lists
 * what each beat shows, so the script lane can write points that land on them. /stage?gallery previews them all.
 */
const scenes: Record<string, ComponentType<SceneProps>> = {
  'hook-pain': HookPain,
  'closeos-intro': CloseosIntro,
  'q2-calibration': Q2Calibration,
  'q3-reconciliation': Q3Reconciliation,
  'this-week-chase': ThisWeekChase,
  'trust-shield': TrustShield,
  'pqc-seal': PqcSeal,
  'pocket-fd': PocketFd,
  'practice-triage': PracticeTriage,
  'assure-ecosystem': AssureEcosystem,
  'close-mic-drop': CloseMicDrop,
  'live-demo': LiveDemo,
};

export function sceneFor(id: string): ComponentType<SceneProps> | undefined {
  return scenes[id];
}

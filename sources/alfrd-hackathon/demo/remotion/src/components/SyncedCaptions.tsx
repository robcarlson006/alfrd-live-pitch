import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import { FINOPS_TOKENS } from "../theme";
import type { CaptionSpeaker, CaptionWord } from "../types";

interface SyncedCaptionsProps {
  captions: CaptionWord[];
}

interface CaptionChunk {
  words: CaptionWord[];
  speaker: CaptionSpeaker;
  startMs: number;
  endMs: number;
}

const MAX_WORDS_PER_CHUNK = 8;

const groupCaptions = (captions: CaptionWord[]): CaptionChunk[] => {
  if (captions.length === 0) return [];

  const chunks: CaptionChunk[] = [];
  let currentWords: CaptionWord[] = [];
  let currentSpeaker: CaptionSpeaker = captions[0].speaker ?? "narrator";

  for (const word of captions) {
    const wordSpeaker: CaptionSpeaker = word.speaker ?? "narrator";
    const speakerChanged = wordSpeaker !== currentSpeaker;
    const chunkFull = currentWords.length >= MAX_WORDS_PER_CHUNK;

    if ((speakerChanged || chunkFull) && currentWords.length > 0) {
      chunks.push({
        words: currentWords,
        speaker: currentSpeaker,
        startMs: currentWords[0].startMs,
        endMs: currentWords[currentWords.length - 1].endMs,
      });
      currentWords = [];
    }

    currentSpeaker = wordSpeaker;
    currentWords.push(word);
  }

  if (currentWords.length > 0) {
    chunks.push({
      words: currentWords,
      speaker: currentSpeaker,
      startMs: currentWords[0].startMs,
      endMs: currentWords[currentWords.length - 1].endMs,
    });
  }

  return chunks;
};

const SpeakerPill: React.FC<{ speaker: CaptionSpeaker }> = ({ speaker }) => {
  if (speaker === "narrator") return null;

  const isAssure = speaker === "assure";

  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        padding: "4px 10px",
        borderRadius: 999,
        fontFamily: FINOPS_TOKENS.fontMono,
        fontSize: 12,
        fontWeight: 600,
        letterSpacing: "0.04em",
        textTransform: "uppercase",
        backgroundColor: isAssure
          ? FINOPS_TOKENS.accentEmeraldBg
          : FINOPS_TOKENS.slatePillBg,
        color: isAssure
          ? FINOPS_TOKENS.accentEmeraldDark
          : FINOPS_TOKENS.slateMid,
        border: `1px solid ${
          isAssure ? "#99F6E4" : FINOPS_TOKENS.borderStrong
        }`,
        marginBottom: 8,
      }}
    >
      <span
        style={{
          width: 6,
          height: 6,
          borderRadius: "50%",
          backgroundColor: isAssure
            ? FINOPS_TOKENS.accentEmerald
            : FINOPS_TOKENS.slateMid,
        }}
      />
      {isAssure ? "ASSURE Voice" : "Fiona · CFO"}
    </div>
  );
};

export const SyncedCaptions: React.FC<SyncedCaptionsProps> = ({ captions }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (captions.length === 0) return null;

  const timeMs = (frame / fps) * 1000;
  const chunks = groupCaptions(captions);

  const activeChunk = chunks.find(
    (chunk, idx) => {
      const nextChunk = chunks[idx + 1];
      const upperBound = nextChunk ? nextChunk.startMs : chunk.endMs + 900;
      return timeMs >= chunk.startMs - 80 && timeMs < upperBound;
    }
  );

  if (!activeChunk) return null;

  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom: 42,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        pointerEvents: "none",
        zIndex: 30,
        padding: "0 80px",
      }}
    >
      <SpeakerPill speaker={activeChunk.speaker} />
      <div
        style={{
          backgroundColor: "rgba(15, 23, 42, 0.90)",
          border: "1px solid rgba(255, 255, 255, 0.14)",
          borderRadius: 10,
          padding: "12px 24px",
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: "6px 9px",
          maxWidth: 1180,
          boxShadow: "0 12px 32px rgba(15, 23, 42, 0.25)",
        }}
      >
        {activeChunk.words.map((word, index) => {
          const isActive = timeMs >= word.startMs && timeMs <= word.endMs;
          const isPast = timeMs > word.endMs;

          return (
            <span
              key={`${word.startMs}-${index}`}
              style={{
                fontFamily: FINOPS_TOKENS.fontSans,
                fontSize: 26,
                fontWeight: isActive ? 700 : 500,
                lineHeight: 1.35,
                color: isActive
                  ? "#FFFFFF"
                  : isPast
                    ? "#CBD5E1"
                    : "#94A3B8",
                backgroundColor: isActive
                  ? FINOPS_TOKENS.accentEmerald
                  : "transparent",
                padding: isActive ? "1px 7px" : "1px 2px",
                borderRadius: 5,
                transition: "background-color 80ms linear",
              }}
            >
              {word.text}
            </span>
          );
        })}
      </div>
    </div>
  );
};

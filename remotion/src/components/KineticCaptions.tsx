import React, { useMemo } from "react";
import { spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { WordTiming } from "../types";

interface CaptionChunk {
  words: WordTiming[];
  start: number;
  end: number;
}

function groupWords(words: WordTiming[], maxWords: number): CaptionChunk[] {
  const chunks: CaptionChunk[] = [];
  let cur: WordTiming[] = [];

  for (const w of words) {
    if (!w.word || !w.word.trim()) continue;
    const prev = cur[cur.length - 1];
    if (prev && w.sceneId !== undefined && prev.sceneId !== undefined && w.sceneId !== prev.sceneId) {
      chunks.push({ words: cur, start: cur[0].start, end: cur[cur.length - 1].end });
      cur = [];
    }
    cur.push(w);
    const endsPunct = /[.!?]$/.test(w.word.trim());
    const totalChars = cur.reduce((acc, item) => acc + item.word.length + 1, 0);
    if (cur.length >= maxWords || endsPunct || totalChars >= (maxWords > 4 ? 42 : 20)) {
      chunks.push({ words: cur, start: cur[0].start, end: cur[cur.length - 1].end });
      cur = [];
    }
  }
  if (cur.length > 0) {
    chunks.push({ words: cur, start: cur[0].start, end: cur[cur.length - 1].end });
  }
  return chunks;
}

export const KineticCaptions: React.FC<{
  words: WordTiming[];
  isShort: boolean;
}> = ({ words, isShort }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const nowSec = frame / fps;

  const chunks = useMemo(() => groupWords(words, isShort ? 3 : 5), [words, isShort]);

  const activeChunk = chunks.find((c) => nowSec >= c.start - 0.04 && nowSec <= c.end + 0.14);
  if (!activeChunk) return null;

  const chunkStartFrame = Math.round(activeChunk.start * fps);
  const chunkPop = spring({
    frame: Math.max(0, frame - chunkStartFrame),
    fps,
    config: { damping: 14, stiffness: 260, mass: 0.6 },
  });

  return (
    <div
      style={{
        position: "absolute",
        left: isShort ? 68 : 140,
        right: isShort ? 170 : 140, // Strictly clears YT Shorts/Reels right-edge buttons
        bottom: isShort ? 395 : 64, // Strictly clears bottom 30% Shorts/Reels UI
        display: "flex",
        justifyContent: "center",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          alignItems: "center",
          gap: isShort ? "10px 26px" : "8px 18px",
          padding: isShort ? "14px 26px" : "12px 28px",
          borderRadius: 20,
          backgroundColor: isShort ? "rgba(8, 11, 20, 0.78)" : "rgba(8, 11, 20, 0.84)",
          boxShadow: "0 10px 20px rgba(0,0,0,0.45)",
          transform: `scale(${0.92 + 0.08 * chunkPop})`,
        }}
      >
        {activeChunk.words.map((w, idx) => {
          const isActive = nowSec >= w.start - 0.03 && nowSec <= w.end + 0.06;
          const wStartFrame = Math.round(w.start * fps);
          const wordPop = isActive
            ? spring({
                frame: Math.max(0, frame - wStartFrame),
                fps,
                config: { damping: 11, stiffness: 290, mass: 0.5 },
              })
            : 0;
          const scale = isActive ? 1.0 + 0.08 * wordPop : 1.0;

          return (
            <span
              key={`${w.word}-${idx}-${w.start}`}
              style={{
                display: "inline-block",
                fontFamily: "'Montserrat', 'Inter', 'Liberation Sans', sans-serif",
                fontWeight: 900,
                fontSize: isShort ? 62 : 42,
                lineHeight: 1.08,
                textTransform: isShort ? "uppercase" : "none",
                color: isActive ? "#FFD60A" : "#FFFFFF",
                WebkitTextStroke: isShort ? "3px #0A0D14" : "2px #0A0D14",
                textShadow: isActive
                  ? "0 6px 0 #0A0D14, 0 0 18px rgba(245,158,11,0.50)"
                  : "0 5px 0 #0A0D14, 0 6px 14px rgba(0,0,0,0.82)",
                backgroundColor: isActive && isShort ? "rgba(245,158,11,0.22)" : undefined,
                borderRadius: 10,
                padding: isActive && isShort ? "2px 10px" : "0 4px",
                transform: `scale(${scale})`,
              }}
            >
              {w.word}
            </span>
          );
        })}
      </div>
    </div>
  );
};

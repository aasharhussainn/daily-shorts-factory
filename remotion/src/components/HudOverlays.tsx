import React from "react";
import { AbsoluteFill, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

const GOLD = "#F59E0B";
const YELLOW = "#FFD60A";
const RED = "#EF4444";

export const TopProgressAndChapter: React.FC<{
  chapterLabel: string;
  progressFraction: number;
  isShort: boolean;
}> = ({ chapterLabel, progressFraction, isShort }) => {
  const frame = useCurrentFrame();
  const pulse = 0.72 + 0.28 * Math.sin(frame * 0.2);

  return (
    <>
      {/* Sleek top progress bar */}
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          right: 0,
          height: isShort ? 8 : 7,
          backgroundColor: "rgba(255,255,255,0.16)",
        }}
      >
        <div
          style={{
            width: `${Math.max(2, Math.min(100, progressFraction * 100))}%`,
            height: "100%",
            background: `linear-gradient(90deg, ${GOLD}, ${YELLOW})`,
            boxShadow: "0 0 12px rgba(245,158,11,0.65)",
          }}
        />
      </div>

      {/* Chapter indicator pill */}
      {chapterLabel && (
        <div
          style={{
            position: "absolute",
            top: isShort ? 120 : 34,
            left: isShort ? 68 : 54,
            display: "flex",
            alignItems: "center",
            gap: 12,
            padding: isShort ? "10px 24px" : "8px 22px",
            borderRadius: 999,
            backgroundColor: "rgba(10, 14, 24, 0.78)",
            border: "2px solid rgba(255,255,255,0.18)",
            fontFamily: "'Inter', 'Liberation Sans', sans-serif",
            fontWeight: 800,
            fontSize: isShort ? 23 : 20,
            letterSpacing: 1.5,
            color: "#F8FAFC",
          }}
        >
          <div
            style={{
              width: 12,
              height: 12,
              borderRadius: "50%",
              backgroundColor: YELLOW,
              opacity: pulse,
              boxShadow: "0 0 10px #FFD60A",
            }}
          />
          {chapterLabel.toUpperCase().slice(0, 38)}
        </div>
      )}
    </>
  );
};

export const SubscribePill: React.FC<{
  isShort: boolean;
  visible: boolean;
  enterFrameOffset: number;
}> = ({ isShort, visible, enterFrameOffset }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (!visible) return null;

  const pop = spring({
    frame: Math.max(0, frame - enterFrameOffset),
    fps,
    config: { damping: 12, stiffness: 200 },
  });
  const pulse = 1.0 + 0.04 * Math.sin(frame * 0.28);

  return (
    <div
      style={{
        position: "absolute",
        ...(isShort
          ? {
              left: 68,
              right: 170,
              bottom: 615,
              justifyContent: "center",
            }
          : {
              top: 32,
              right: 54,
            }),
        display: "flex",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 14,
          padding: isShort ? "12px 24px" : "9px 20px",
          borderRadius: 999,
          backgroundColor: "rgba(10, 14, 24, 0.90)",
          border: `3px solid ${RED}`,
          boxShadow: "0 12px 30px rgba(0,0,0,0.6), 0 0 22px rgba(239,68,68,0.35)",
          transform: `scale(${pop * pulse})`,
        }}
      >
        <div
          style={{
            width: isShort ? 46 : 38,
            height: isShort ? 32 : 26,
            borderRadius: 8,
            backgroundColor: RED,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <svg width="16" height="16" viewBox="0 0 24 24">
            <polygon points="7,4 21,12 7,20" fill="#FFFFFF" />
          </svg>
        </div>
        <span
          style={{
            fontFamily: "'Inter', 'Liberation Sans', sans-serif",
            fontWeight: 900,
            fontSize: isShort ? 22 : 19,
            letterSpacing: 0.8,
            color: "#FFFFFF",
            whiteSpace: "nowrap",
          }}
        >
          {isShort ? "LIKE & SUBSCRIBE FOR DAILY STORIES" : "LIKE & SUBSCRIBE · DAILY STORIES"}
        </span>
      </div>
    </div>
  );
};

export const ShortCoverIntro: React.FC<{
  coverImageSrc?: string;
  coverHook?: string;
  coverHighlightWord?: string;
}> = ({ coverImageSrc, coverHook, coverHighlightWord }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const solidEnd = Math.round(0.45 * fps);
  const fadeStart = Math.round(1.55 * fps);
  const holdEnd = Math.round(1.85 * fps);

  if (frame >= holdEnd) return null;

  // Frame 0..0.45s: full bright cover.jpg (ZERO fade-from-black!)
  if (frame < solidEnd && coverImageSrc) {
    return (
      <AbsoluteFill>
        <Img
          src={staticFile(coverImageSrc)}
          style={{ width: "100%", height: "100%", objectFit: "cover" }}
        />
      </AbsoluteFill>
    );
  }

  // 0.45s..1.85s: baked-in topic title overlay fallback over live moving Pixabay B-roll
  const opacity = interpolate(frame, [fadeStart, holdEnd], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const words = (coverHook || "").toUpperCase().split(/\s+/).filter(Boolean).slice(0, 5);
  const hi = (coverHighlightWord || "").toUpperCase();

  return (
    <AbsoluteFill
      style={{
        left: 72,
        right: 176,
        top: 520,
        bottom: 580,
        width: "auto",
        height: "auto",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        textAlign: "center",
        opacity,
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          fontFamily: "'Montserrat', 'Inter', 'Liberation Sans', sans-serif",
          fontWeight: 900,
          fontSize: 82,
          lineHeight: 1.06,
          textShadow: "0 8px 0 #0A0D14, 0 12px 30px rgba(0,0,0,0.9)",
          WebkitTextStroke: "4px #0A0D14",
        }}
      >
        {words.map((tk, i) => (
          <span
            key={i}
            style={{
              display: "inline-block",
              margin: "0 10px",
              color: tk === hi ? YELLOW : "#FFFFFF",
            }}
          >
            {tk}
          </span>
        ))}
      </div>
    </AbsoluteFill>
  );
};

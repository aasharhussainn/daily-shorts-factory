import React from "react";
import {
  AbsoluteFill,
  Img,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import type { TransitionType, VisualCut } from "../types";

const CutContent: React.FC<{
  cut: VisualCut;
  accentColor: string;
  cutIndex: number;
  isShort: boolean;
}> = ({ cut, accentColor, cutIndex, isShort }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();

  const durFrames = Math.max(12, Math.round((cut.endSec - cut.startSec) * fps));
  const trans: TransitionType = cut.transition || "zoom_cut";

  // Modern punchy entry transitions (6-8 frames, zero slow fades!)
  const enterSpring = spring({
    frame,
    fps,
    config: { damping: 16, stiffness: 220, mass: 0.75 },
  });

  let translateX = 0;
  let translateY = 0;
  let scale = 1.03;
  let flashOpacity = 0;

  if (cutIndex > 0) {
    if (trans === "whip_pan") {
      const dir = cutIndex % 2 === 0 ? 1 : -1;
      translateX = interpolate(frame, [0, 6], [dir * width * 0.28, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      scale = interpolate(frame, [0, 6], [1.18, 1.03], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
    } else if (trans === "zoom_cut") {
      scale = interpolate(enterSpring, [0, 1], [1.22, 1.03]);
    } else if (trans === "slide_left") {
      translateX = interpolate(enterSpring, [0, 1], [width * 0.22, 0]);
      scale = 1.05;
    } else if (trans === "flash_cut") {
      flashOpacity = interpolate(frame, [0, 4], [0.68, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      scale = interpolate(frame, [0, 5], [1.1, 1.03], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
    } else {
      // scale_pop
      scale = interpolate(enterSpring, [0, 1], [0.92, 1.03]);
      translateY = interpolate(enterSpring, [0, 1], [24, 0]);
    }
  }

  // Subtle living motion across the 2-4s cut (keeps B-roll feeling energetic)
  const driftX = interpolate(frame, [0, durFrames], [-8, 8], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const mediaStyle: React.CSSProperties = {
    width: "100%",
    height: "100%",
    objectFit: "cover",
    transform: `translate(${translateX + driftX}px, ${translateY}px) scale(${scale})`,
  };

  let visual: React.ReactNode;
  if (cut.mediaType === "video" && cut.src) {
    visual = (
      <OffthreadVideo
        src={staticFile(cut.src)}
        muted
        startFrom={Math.max(0, Math.round((cut.trimStartSec || 0) * fps))}
        style={mediaStyle}
      />
    );
  } else if (cut.mediaType === "image" && cut.src) {
    // Rare historical fallback ONLY: modern 3D-tilted floating archival showcase frame
    const rotY = interpolate(frame, [0, durFrames], [cutIndex % 2 === 0 ? -6 : 6, cutIndex % 2 === 0 ? 4 : -4]);
    const rotX = interpolate(frame, [0, durFrames], [3, -2]);
    const pop = spring({ frame, fps, config: { damping: 14, stiffness: 140 } });
    const cardW = isShort ? Math.round(width * 0.86) : Math.round(width * 0.72);
    const cardH = isShort ? Math.round(height * 0.44) : Math.round(height * 0.64);
    visual = (
      <AbsoluteFill style={{ backgroundColor: "#090D16", overflow: "hidden" }}>
        {/* Ambient low-opacity backdrop (zero per-frame CSS blur filter!) */}
        <Img
          src={staticFile(cut.src)}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
            opacity: 0.22,
            transform: "scale(1.12)",
          }}
        />
        {/* Floating 3D-perspective editorial frame */}
        <AbsoluteFill
          style={{
            alignItems: "center",
            justifyContent: "center",
            paddingBottom: isShort ? 180 : 40,
            perspective: "1200px",
          }}
        >
          <div
            style={{
              width: cardW,
              height: cardH,
              borderRadius: 24,
              overflow: "hidden",
              border: `3px solid ${accentColor}99`,
              boxShadow: "0 32px 70px rgba(0,0,0,0.72), 0 0 40px rgba(245,158,11,0.18)",
              transform: `scale(${0.86 + 0.14 * pop}) rotateY(${rotY}deg) rotateX(${rotX}deg) translate(${translateX}px, ${translateY}px)`,
            }}
          >
            <Img
              src={staticFile(cut.src)}
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                filter: "contrast(1.12) saturate(1.12)",
              }}
            />
          </div>
        </AbsoluteFill>
      </AbsoluteFill>
    );
  } else {
    // Animated dark editorial motion-graphics studio canvas (offline / mock fallback)
    const palettes = [
      ["#0C1322", "#1C2E4A", "#F59E0B"],
      ["#120E1D", "#2E2048", "#38BDF8"],
      ["#0B1A17", "#183B32", "#22C55E"],
      ["#19110E", "#3D2618", "#F97316"],
    ];
    const [cDark, cMid, cGlow] = palettes[cutIndex % palettes.length];
    const orbX = 25 + 50 * (0.5 + 0.5 * Math.sin(frame * 0.03 + cutIndex * 1.4));
    const orbY = 30 + 35 * (0.5 + 0.5 * Math.cos(frame * 0.025 + cutIndex * 1.1));
    const gridShift = (frame * 1.2) % 80;
    visual = (
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at ${orbX}% ${orbY}%, ${cMid} 0%, ${cDark} 70%)`,
          transform: `translateX(${translateX}px) scale(${scale})`,
          overflow: "hidden",
        }}
      >
        {/* Animated perspective grid */}
        <div
          style={{
            position: "absolute",
            inset: -80,
            backgroundImage: `linear-gradient(to right, rgba(255,255,255,0.06) 1px, transparent 1px),
                              linear-gradient(to bottom, rgba(255,255,255,0.06) 1px, transparent 1px)`,
            backgroundSize: "80px 80px",
            transform: `translate(${gridShift}px, ${gridShift * 0.5}px)`,
          }}
        />
        {/* Soft pulsing accent orb (radial-gradient already feathers smoothly — no costly blur filter) */}
        <div
          style={{
            position: "absolute",
            left: `${orbX - 20}%`,
            top: `${orbY - 15}%`,
            width: isShort ? 680 : 880,
            height: isShort ? 680 : 880,
            borderRadius: "50%",
            background: `radial-gradient(circle, ${cGlow}38 0%, ${cGlow}14 38%, transparent 72%)`,
          }}
        />
        {/* Animated radar rings */}
        {[240, 420, 620].map((r, ri) => (
          <div
            key={r}
            style={{
              position: "absolute",
              left: "50%",
              top: isShort ? "44%" : "50%",
              width: r + Math.sin(frame * 0.06 + ri) * 18,
              height: r + Math.sin(frame * 0.06 + ri) * 18,
              marginLeft: -(r + Math.sin(frame * 0.06 + ri) * 18) / 2,
              marginTop: -(r + Math.sin(frame * 0.06 + ri) * 18) / 2,
              borderRadius: "50%",
              border: `2px solid ${accentColor}26`,
            }}
          />
        ))}
      </AbsoluteFill>
    );
  }

  return (
    <AbsoluteFill style={{ overflow: "hidden", backgroundColor: "#080B12" }}>
      {visual}
      {flashOpacity > 0.01 && (
        <AbsoluteFill
          style={{
            background: `linear-gradient(135deg, rgba(255,255,255,${flashOpacity}) 0%, rgba(255,214,10,${flashOpacity * 0.55}) 100%)`,
            pointerEvents: "none",
          }}
        />
      )}
    </AbsoluteFill>
  );
};

// Lightweight pre-computed dot-matrix grain offset (zero per-frame SVG feTurbulence CPU stall!)
const GRAIN_OFFSETS = [
  [0, 0],
  [17, 29],
  [41, 11],
  [7, 53],
  [29, 37],
  [53, 19],
];

export const BrollLayer: React.FC<{
  cuts: VisualCut[];
  accentColor: string;
  isShort: boolean;
}> = ({ cuts, accentColor, isShort }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Subtle animated light-leak sweep position
  const leakPos = interpolate(frame % 240, [0, 240], [-30, 130]);
  const [gx, gy] = GRAIN_OFFSETS[Math.floor(frame / 2) % GRAIN_OFFSETS.length];

  return (
    <AbsoluteFill>
      {cuts.map((cut, idx) => {
        const startFrame = Math.max(0, Math.round(cut.startSec * fps));
        const endFrame = Math.max(startFrame + 6, Math.round(cut.endSec * fps));
        return (
          <Sequence
            key={`${cut.src}-${idx}-${startFrame}`}
            from={startFrame}
            durationInFrames={endFrame - startFrame}
          >
            <CutContent
              cut={cut}
              accentColor={accentColor}
              cutIndex={idx}
              isShort={isShort}
            />
          </Sequence>
        );
      })}

      {/* Modern cinematic dark editorial vignette */}
      <AbsoluteFill
        style={{
          background: isShort
            ? "linear-gradient(180deg, rgba(6,9,16,0.68) 0%, rgba(6,9,16,0.18) 26%, rgba(6,9,16,0.22) 56%, rgba(6,9,16,0.88) 100%)"
            : "linear-gradient(180deg, rgba(6,9,16,0.52) 0%, rgba(6,9,16,0.16) 28%, rgba(6,9,16,0.20) 64%, rgba(6,9,16,0.82) 100%)",
          pointerEvents: "none",
        }}
      />

      {/* Subtle warm gold / cyan cinematic light-leak sweep */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 35% 60% at ${leakPos}% 18%, rgba(245,158,11,0.13) 0%, rgba(56,189,248,0.06) 45%, transparent 72%)`,
          pointerEvents: "none",
        }}
      />

      {/* Fast CSS film-grain shimmer (replaces costly per-frame feTurbulence filter) */}
      <AbsoluteFill
        style={{
          opacity: 0.045,
          pointerEvents: "none",
          backgroundImage:
            "radial-gradient(rgba(255,255,255,0.75) 0.7px, transparent 0.7px), radial-gradient(rgba(255,214,10,0.55) 0.6px, transparent 0.6px)",
          backgroundSize: "18px 18px, 27px 27px",
          backgroundPosition: `${gx}px ${gy}px, ${-gy}px ${gx}px`,
        }}
      />
    </AbsoluteFill>
  );
};

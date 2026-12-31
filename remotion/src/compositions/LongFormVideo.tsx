import React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { BrollLayer } from "../components/BrollLayer";
import { SubscribePill, TopProgressAndChapter } from "../components/HudOverlays";
import { KineticCaptions } from "../components/KineticCaptions";
import { MotionGraphicOverlay } from "../components/MotionGraphics";
import type { TimelineProps } from "../types";

export const LongFormVideo: React.FC<TimelineProps> = (props) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const nowSec = frame / fps;

  const activeScene =
    props.scenes.find((s) => nowSec >= s.startSec && nowSec <= s.endSec) ||
    props.scenes[props.scenes.length - 1];

  const pStart = props.globalProgressStart ?? 0;
  const pEnd = props.globalProgressEnd ?? 1;
  const localFrac = durationInFrames > 0 ? frame / durationInFrames : 0;
  const globalFrac = pStart + (pEnd - pStart) * localFrac;

  const isChapterOpener = activeScene?.motionGraphic === "chapter_opener";

  return (
    <AbsoluteFill style={{ backgroundColor: "#080B12" }}>
      {/* Layer 1: Fast-cut moving HD Pixabay B-roll + 3D archival fallback + light leaks + grain */}
      {props.scenes.map((scene) => {
        const sFrame = Math.max(0, Math.round(scene.startSec * fps));
        const eFrame = Math.max(sFrame + 6, Math.round(scene.endSec * fps));
        return (
          <Sequence
            key={`broll-${scene.sceneId}-${sFrame}`}
            from={sFrame}
            durationInFrames={eFrame - sFrame}
          >
            <BrollLayer
              cuts={scene.cuts.map((c) => ({
                ...c,
                startSec: Math.max(0, c.startSec - scene.startSec),
                endSec: Math.max(0.4, c.endSec - scene.startSec),
              }))}
              accentColor={scene.accentColor || "#F59E0B"}
              isShort={false}
            />
          </Sequence>
        );
      })}

      {/* Layer 2: Spring-driven animated motion-graphics overlays per beat */}
      {props.scenes.map((scene) => {
        const sFrame = Math.max(0, Math.round(scene.startSec * fps));
        const eFrame = Math.max(sFrame + 6, Math.round(scene.endSec * fps));
        return (
          <Sequence
            key={`mg-${scene.sceneId}-${sFrame}`}
            from={sFrame}
            durationInFrames={eFrame - sFrame}
          >
            <MotionGraphicOverlay scene={scene} isShort={false} />
          </Sequence>
        );
      })}

      {/* Layer 3: Sleek global progress bar + chapter badge */}
      <TopProgressAndChapter
        chapterLabel={isChapterOpener ? "" : activeScene?.chapterLabel || ""}
        progressFraction={globalFrac}
        isShort={false}
      />

      {/* Layer 4: Non-intrusive top-right Subscribe pill on mid/finale chapters */}
      <SubscribePill
        isShort={false}
        visible={Boolean(props.showSubscribePill) && !isChapterOpener}
        enterFrameOffset={Math.round(1.0 * fps)}
      />

      {/* Layer 5: Kinetic word-by-word documentary captions */}
      <KineticCaptions words={props.words} isShort={false} />

      {/* Layer 6: Optional chapter audio (long-form usually muxes master WAV in FFmpeg concat pass) */}
      {props.audioSrc && <Audio src={staticFile(props.audioSrc)} />}
    </AbsoluteFill>
  );
};

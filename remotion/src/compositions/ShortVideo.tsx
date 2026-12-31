import React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { BrollLayer } from "../components/BrollLayer";
import {
  ShortCoverIntro,
  SubscribePill,
  TopProgressAndChapter,
} from "../components/HudOverlays";
import { KineticCaptions } from "../components/KineticCaptions";
import { MotionGraphicOverlay } from "../components/MotionGraphics";
import type { TimelineProps } from "../types";

export const ShortVideo: React.FC<TimelineProps> = (props) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const nowSec = frame / fps;

  const activeScene =
    props.scenes.find((s) => nowSec >= s.startSec && nowSec <= s.endSec) ||
    props.scenes[props.scenes.length - 1];

  const coverHoldEndFrame = Math.round(1.85 * fps);
  const subStartFrame = Math.max(coverHoldEndFrame, durationInFrames - Math.round(4.2 * fps));
  const progFrac = durationInFrames > 0 ? frame / durationInFrames : 0;

  return (
    <AbsoluteFill style={{ backgroundColor: "#080B12" }}>
      {/* Layer 1: Real moving HD Pixabay B-roll cuts + vignette + light-leak + film grain */}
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
              accentColor={scene.accentColor || "#FFD60A"}
              isShort
            />
          </Sequence>
        );
      })}

      {/* Layer 2: Animated React/SVG motion graphics (delayed cleanly past cover fallback) */}
      {props.scenes.map((scene) => {
        const rawStart = Math.max(0, Math.round(scene.startSec * fps));
        const sFrame = scene.sceneId === 1 ? Math.max(rawStart, coverHoldEndFrame - 4) : rawStart;
        const eFrame = Math.max(sFrame + 6, Math.round(scene.endSec * fps));
        return (
          <Sequence
            key={`mg-${scene.sceneId}-${sFrame}`}
            from={sFrame}
            durationInFrames={eFrame - sFrame}
          >
            <MotionGraphicOverlay scene={scene} isShort />
          </Sequence>
        );
      })}

      {/* Layer 3: Global HUD progress bar & chapter indicator */}
      {frame >= Math.round(0.45 * fps) && (
        <TopProgressAndChapter
          chapterLabel={activeScene?.chapterLabel || "EXPLAINED"}
          progressFraction={progFrac}
          isShort
        />
      )}

      {/* Layer 4: Pulsing Subscribe / Like CTA Pill (final 4.2s) */}
      <SubscribePill
        isShort
        visible={props.showSubscribePill !== false && frame >= subStartFrame}
        enterFrameOffset={subStartFrame}
      />

      {/* Layer 5: Word-by-word kinetic pop-in captions strictly inside center safe zone */}
      {frame >= Math.round(0.45 * fps) && <KineticCaptions words={props.words} isShort />}

      {/* Layer 6: Bright 0.0-0.45s cover.jpg + 0.45-1.85s baked-in topic title fallback */}
      {props.showCoverIntro !== false && (
        <ShortCoverIntro
          coverImageSrc={props.coverImageSrc}
          coverHook={props.coverHook}
          coverHighlightWord={props.coverHighlightWord}
        />
      )}

      {/* Layer 7: Mastered voiceover + hook riser + transition whooshes + ducked music */}
      {props.audioSrc && <Audio src={staticFile(props.audioSrc)} />}
    </AbsoluteFill>
  );
};

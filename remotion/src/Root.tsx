import React from "react";
import { Composition } from "remotion";
import { LongFormVideo } from "./compositions/LongFormVideo";
import { ShortVideo } from "./compositions/ShortVideo";
import type { TimelineProps } from "./types";

const DEFAULT_SHORT_PROPS: TimelineProps = {
  format: "short",
  fps: 30,
  width: 1080,
  height: 1920,
  totalDurationSec: 5,
  scenes: [
    {
      sceneId: 1,
      startSec: 0,
      endSec: 5,
      chapterLabel: "01 · DEMO",
      accentColor: "#FFD60A",
      motionGraphic: "broll_kinetic",
      iconHint: "bolt",
      data: {
        badge: "REMOTION ENGINE",
        headline: "MODERN ANIMATED SHORTS",
        highlight_word: "ANIMATED",
      },
      cuts: [
        {
          src: "",
          mediaType: "gradient",
          startSec: 0,
          endSec: 2.5,
          trimStartSec: 0,
          transition: "zoom_cut",
        },
        {
          src: "",
          mediaType: "gradient",
          startSec: 2.5,
          endSec: 5,
          trimStartSec: 0,
          transition: "whip_pan",
        },
      ],
    },
  ],
  words: [
    { word: "Modern", start: 0.6, end: 1.1, sceneId: 1 },
    { word: "animated", start: 1.1, end: 1.6, sceneId: 1 },
    { word: "Shorts!", start: 1.6, end: 2.2, sceneId: 1 },
  ],
};

const DEFAULT_LONGFORM_PROPS: TimelineProps = {
  ...DEFAULT_SHORT_PROPS,
  format: "longform",
  width: 1920,
  height: 1080,
  showSubscribePill: false,
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="ShortVideo"
        component={ShortVideo}
        fps={30}
        width={1080}
        height={1920}
        durationInFrames={150}
        defaultProps={DEFAULT_SHORT_PROPS}
        calculateMetadata={async ({ props }) => {
          const fps = props.fps || 30;
          return {
            fps,
            width: props.width || 1080,
            height: props.height || 1920,
            durationInFrames: Math.max(30, Math.ceil((props.totalDurationSec || 5) * fps)),
          };
        }}
      />
      <Composition
        id="LongFormVideo"
        component={LongFormVideo}
        fps={30}
        width={1920}
        height={1080}
        durationInFrames={150}
        defaultProps={DEFAULT_LONGFORM_PROPS}
        calculateMetadata={async ({ props }) => {
          const fps = props.fps || 30;
          return {
            fps,
            width: props.width || 1920,
            height: props.height || 1080,
            durationInFrames: Math.max(30, Math.ceil((props.totalDurationSec || 5) * fps)),
          };
        }}
      />
    </>
  );
};

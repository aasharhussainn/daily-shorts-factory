export interface WordTiming {
  word: string;
  start: number;
  end: number;
  sceneId?: number;
}

export type TransitionType =
  | "whip_pan"
  | "zoom_cut"
  | "slide_left"
  | "flash_cut"
  | "scale_pop";

export interface VisualCut {
  src: string;
  mediaType: "video" | "image" | "gradient";
  startSec: number;
  endSec: number;
  trimStartSec: number;
  transition: TransitionType;
  focalX?: number;
  focalY?: number;
}

export type MotionGraphicType =
  | "broll_kinetic"
  | "stat_counter"
  | "stat_bars"
  | "comparison_card"
  | "svg_callout"
  | "floating_3d_card"
  | "news_clipping"
  | "timeline_steps"
  | "chapter_opener";

export interface SceneBlock {
  sceneId: number;
  startSec: number;
  endSec: number;
  chapterLabel: string;
  accentColor: string;
  motionGraphic: MotionGraphicType;
  iconHint: string;
  data: Record<string, any>;
  cuts: VisualCut[];
}

export interface TimelineProps {
  format: "short" | "longform";
  fps: number;
  width: number;
  height: number;
  totalDurationSec: number;
  audioSrc?: string;
  coverImageSrc?: string;
  coverHook?: string;
  coverHighlightWord?: string;
  topicCategory?: string;
  scenes: SceneBlock[];
  words: WordTiming[];
  globalProgressStart?: number;
  globalProgressEnd?: number;
  showSubscribePill?: boolean;
  showCoverIntro?: boolean;
  [key: string]: unknown;
}

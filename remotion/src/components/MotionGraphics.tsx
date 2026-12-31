import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { SceneBlock } from "../types";
import {
  AnimatedCircleHighlight,
  AnimatedCurvedArrow,
  AnimatedIcon,
} from "./AnimatedIcons";

const GOLD = "#F59E0B";
const YELLOW = "#FFD60A";
const RED = "#EF4444";
const GREEN = "#22C55E";
const CYAN = "#38BDF8";

const FONT_DISPLAY = "'Montserrat', 'Inter', 'Liberation Sans', sans-serif";
const FONT_BODY = "'Inter', 'Liberation Sans', 'DejaVu Sans', sans-serif";
const FONT_SERIF = "'Roboto Slab', 'Liberation Serif', Georgia, serif";

export const MotionGraphicOverlay: React.FC<{
  scene: SceneBlock;
  isShort: boolean;
}> = ({ scene, isShort }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();

  const accent = scene.accentColor || YELLOW;
  const d = scene.data || {};
  const enter = spring({
    frame,
    fps,
    config: { damping: 13, stiffness: 170, mass: 0.8 },
  });
  const durFrames = Math.max(20, Math.round((scene.endSec - scene.startSec) * fps));

  // Gentle 3D camera float so floating cards feel alive every frame
  const floatRotY = Math.sin(frame * 0.045) * 3.2;
  const floatRotX = Math.cos(frame * 0.038) * 2.0;

  const safeStyle: React.CSSProperties = isShort
    ? {
        position: "absolute",
        left: 70,
        right: 170, // Strictly clears right 15% YT Shorts / IG Reels buttons
        top: 250,
      }
    : {
        position: "absolute",
        left: 86,
        right: 86,
        top: 130,
      };

  switch (scene.motionGraphic) {
    // -----------------------------------------------------------------------
    // 1. CHAPTER OPENER (16:9 Long-Form)
    // -----------------------------------------------------------------------
    case "chapter_opener": {
      const chNum = String(d.chapter_num || scene.chapterLabel || "CHAPTER").toUpperCase();
      const heading = String(d.heading || scene.chapterLabel || "THE STORY").toUpperCase();
      const sub = String(d.subtitle || "");
      const barW = interpolate(frame, [6, 28], [0, 360], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      return (
        <AbsoluteFill
          style={{
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: "rgba(6, 9, 18, 0.56)",
            padding: "0 120px",
          }}
        >
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              textAlign: "center",
              transform: `translateY(${(1 - enter) * 45}px) scale(${0.92 + 0.08 * enter})`,
              opacity: enter,
            }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 14,
                backgroundColor: GOLD,
                color: "#0C1018",
                padding: "10px 28px",
                borderRadius: 999,
                fontFamily: FONT_BODY,
                fontWeight: 800,
                fontSize: 28,
                letterSpacing: 2,
                boxShadow: "0 8px 18px rgba(245,158,11,0.35)",
              }}
            >
              <AnimatedIcon name={scene.iconHint} size={30} color="#0C1018" />
              {chNum}
            </div>
            <div
              style={{
                marginTop: 28,
                fontFamily: FONT_DISPLAY,
                fontWeight: 900,
                fontSize: isShort ? 70 : 88,
                lineHeight: 1.06,
                color: "#FFFFFF",
                textShadow: "0 10px 30px rgba(0,0,0,0.85)",
                maxWidth: 1400,
              }}
            >
              {heading}
            </div>
            <div
              style={{
                marginTop: 24,
                width: barW,
                height: 8,
                borderRadius: 4,
                background: `linear-gradient(90deg, ${GOLD}, ${YELLOW})`,
              }}
            />
            {sub && (
              <div
                style={{
                  marginTop: 24,
                  fontFamily: FONT_BODY,
                  fontWeight: 600,
                  fontSize: 32,
                  color: "#E2E8F0",
                  textShadow: "0 6px 18px rgba(0,0,0,0.8)",
                }}
              >
                {sub}
              </div>
            )}
          </div>
        </AbsoluteFill>
      );
    }

    // -----------------------------------------------------------------------
    // 2. ANIMATED NUMBER COUNTER + STAT BARS
    // -----------------------------------------------------------------------
    case "stat_counter":
    case "stat_bars": {
      const rawVal = d.stat_value ?? 100;
      const numMatch = String(rawVal).match(/(\d[\d,.]*)/);
      const targetNum = numMatch ? parseFloat(numMatch[1].replace(/,/g, "")) : 100;
      const hasDecimal = numMatch ? numMatch[1].includes(".") : false;
      const prefix = String(d.stat_prefix || (numMatch ? String(rawVal).slice(0, numMatch.index) : ""));
      const suffix = String(
        d.stat_suffix ||
          (numMatch ? String(rawVal).slice((numMatch.index || 0) + numMatch[1].length) : "")
      );
      const countProg = interpolate(frame, [4, 34], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      const easedCount = 1 - Math.pow(1 - countProg, 3);
      const curVal = targetNum * easedCount;
      const formatted = hasDecimal
        ? curVal.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })
        : Math.round(curVal).toLocaleString("en-US");

      const statLabel = String(d.stat_label || "KEY NUMBER").toUpperCase();
      const subNote = String(d.sub_note || "");
      const barPct = Math.max(15, Math.min(100, Number(d.bar_pct || 84)));
      const bars = [0.28, 0.46, 0.68, barPct / 100];

      return (
        <div style={{ ...safeStyle, perspective: "1200px" }}>
          <div
            style={{
              maxWidth: isShort ? "100%" : 790,
              backgroundColor: "rgba(10, 14, 24, 0.88)",
              border: `3px solid ${accent}`,
              borderRadius: 28,
              padding: isShort ? "34px 36px" : "36px 42px",
              boxShadow: "0 16px 24px rgba(0,0,0,0.60), 0 0 20px rgba(245,158,11,0.18)",
              transform: `scale(${0.86 + 0.14 * enter}) rotateY(${floatRotY}deg) rotateX(${floatRotX}deg)`,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <AnimatedIcon name={scene.iconHint || "chart"} size={38} color={accent} />
              <div
                style={{
                  fontFamily: FONT_BODY,
                  fontWeight: 800,
                  fontSize: isShort ? 23 : 22,
                  letterSpacing: 2,
                  color: "#94A3B8",
                }}
              >
                DATA BREAKDOWN
              </div>
            </div>

            <div
              style={{
                marginTop: 14,
                fontFamily: FONT_DISPLAY,
                fontWeight: 900,
                fontSize: isShort ? (formatted.length > 6 ? 86 : 112) : 108,
                lineHeight: 1.0,
                color: YELLOW,
                textShadow: "0 8px 24px rgba(255,214,10,0.28)",
              }}
            >
              {prefix}
              {formatted}
              {suffix}
            </div>

            <div
              style={{
                marginTop: 16,
                fontFamily: FONT_BODY,
                fontWeight: 800,
                fontSize: isShort ? 30 : 28,
                color: "#F8FAFC",
                lineHeight: 1.2,
              }}
            >
              {statLabel}
            </div>

            {/* Animated 4-bar spring chart */}
            <div
              style={{
                marginTop: 26,
                display: "flex",
                alignItems: "flex-end",
                gap: isShort ? 18 : 26,
                height: isShort ? 130 : 140,
                borderBottom: "3px solid rgba(255,255,255,0.2)",
                paddingBottom: 2,
              }}
            >
              {bars.map((frac, bi) => {
                const barSp = spring({
                  frame: Math.max(0, frame - 8 - bi * 4),
                  fps,
                  config: { damping: 12, stiffness: 150 },
                });
                const hPx = Math.max(12, Math.round((isShort ? 116 : 126) * frac * barSp));
                const bgCol = bi === 3 ? YELLOW : bi === 2 ? CYAN : "#475569";
                return (
                  <div
                    key={bi}
                    style={{
                      flex: 1,
                      height: hPx,
                      borderRadius: "10px 10px 2px 2px",
                      backgroundColor: bgCol,
                      boxShadow: bi === 3 ? "0 0 22px rgba(255,214,10,0.45)" : undefined,
                    }}
                  />
                );
              })}
            </div>

            {subNote && (
              <div
                style={{
                  marginTop: 14,
                  fontFamily: FONT_BODY,
                  fontWeight: 500,
                  fontSize: 20,
                  color: "#94A3B8",
                }}
              >
                {subNote}
              </div>
            )}
          </div>

          {!isShort && (
            <AnimatedCurvedArrow
              width={width}
              height={height}
              startX={820}
              startY={90}
              ctrlX={740}
              ctrlY={220}
              endX={625}
              endY={325}
              color={RED}
              strokeWidth={9}
              delayFrames={18}
            />
          )}
        </div>
      );
    }

    // -----------------------------------------------------------------------
    // 3. 3D COMPARISON CARD (MYTH vs REALITY)
    // -----------------------------------------------------------------------
    case "comparison_card": {
      const topLabel = String(d.top_label || d.left_label || "MYTH").toUpperCase();
      const topText = String(d.top_text || d.left_text || "");
      const botLabel = String(d.bottom_label || d.right_label || "REALITY").toUpperCase();
      const botText = String(d.bottom_text || d.right_text || "");

      const p1 = spring({ frame, fps, config: { damping: 14, stiffness: 180 } });
      const vsPop = spring({ frame: Math.max(0, frame - 10), fps, config: { damping: 10, stiffness: 220 } });
      const p2 = spring({ frame: Math.max(0, frame - 16), fps, config: { damping: 14, stiffness: 180 } });

      const CardBox = (
        label: string,
        text: string,
        bg: string,
        border: string,
        badgeBg: string,
        badgeColor: string,
        xShift: number
      ) => (
        <div
          style={{
            flex: isShort ? undefined : 1,
            width: isShort ? "100%" : undefined,
            boxSizing: "border-box",
            backgroundColor: bg,
            border: `4px solid ${border}`,
            borderRadius: 24,
            padding: isShort ? "28px 30px" : "34px 36px",
            boxShadow: "0 14px 22px rgba(0,0,0,0.58)",
            transform: `translateX(${xShift}px) rotateY(${floatRotY * 0.7}deg)`,
          }}
        >
          <div
            style={{
              display: "inline-block",
              backgroundColor: badgeBg,
              color: badgeColor,
              padding: "8px 20px",
              borderRadius: 10,
              fontFamily: FONT_BODY,
              fontWeight: 900,
              fontSize: 22,
              letterSpacing: 1.5,
            }}
          >
            {label}
          </div>
          <div
            style={{
              marginTop: 18,
              fontFamily: FONT_DISPLAY,
              fontWeight: 800,
              fontSize: isShort ? 36 : 38,
              lineHeight: 1.2,
              color: "#FFFFFF",
            }}
          >
            {text}
          </div>
        </div>
      );

      return (
        <div
          style={{
            ...safeStyle,
            top: isShort ? 310 : 210,
            perspective: "1200px",
            display: "flex",
            flexDirection: isShort ? "column" : "row",
            alignItems: "center",
            gap: isShort ? 22 : 40,
          }}
        >
          {CardBox(topLabel, topText, "rgba(42,16,22,0.92)", RED, RED, "#FFFFFF", (1 - p1) * -140)}
          <div
            style={{
              width: 92,
              height: 92,
              borderRadius: "50%",
              backgroundColor: YELLOW,
              border: "6px solid #0A0D14",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontFamily: FONT_DISPLAY,
              fontWeight: 900,
              fontSize: 38,
              color: "#0A0D14",
              flexShrink: 0,
              transform: `scale(${vsPop})`,
              boxShadow: "0 8px 18px rgba(255,214,10,0.38)",
            }}
          >
            VS
          </div>
          {CardBox(botLabel, botText, "rgba(12,38,28,0.92)", GREEN, GREEN, "#091811", (1 - p2) * 140)}
        </div>
      );
    }

    // -----------------------------------------------------------------------
    // 4. ARCHIVAL NEWS CLIPPING + SWEEPING YELLOW HIGHLIGHTER
    // -----------------------------------------------------------------------
    case "news_clipping": {
      const source = String(d.source || "DOCUMENTED ARCHIVE").toUpperCase();
      const headline = String(d.headline || "Verified Report");
      const quote = String(d.quote || "");
      const hiProg = interpolate(frame, [14, 38], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      const stampPop = spring({ frame: Math.max(0, frame - 32), fps, config: { damping: 10, stiffness: 250 } });

      return (
        <div
          style={{
            ...safeStyle,
            left: isShort ? 70 : undefined,
            right: isShort ? 170 : 90,
            top: isShort ? 330 : 175,
            maxWidth: isShort ? "100%" : 780,
            perspective: "1200px",
          }}
        >
          <div
            style={{
              backgroundColor: "#F7F2E6",
              border: "3px solid #D6CCB6",
              borderRadius: 18,
              padding: isShort ? "32px 32px" : "36px 40px",
              color: "#181B22",
              boxShadow: "0 16px 24px rgba(0,0,0,0.62)",
              transform: `scale(${0.86 + 0.14 * enter}) rotate(${isShort ? -1.4 : -1.8}deg) rotateY(${floatRotY * 0.6}deg)`,
              position: "relative",
            }}
          >
            <div
              style={{
                fontFamily: FONT_BODY,
                fontWeight: 900,
                fontSize: 20,
                letterSpacing: 2,
                color: "#991B1B",
                borderBottom: "4px solid #1E242E",
                paddingBottom: 12,
                display: "flex",
                alignItems: "center",
                gap: 10,
              }}
            >
              <AnimatedIcon name="search" size={24} color="#991B1B" />
              {source}
            </div>
            <div
              style={{
                marginTop: 18,
                fontFamily: FONT_SERIF,
                fontWeight: 800,
                fontSize: isShort ? 38 : 42,
                lineHeight: 1.15,
              }}
            >
              {headline}
            </div>
            <div
              style={{
                marginTop: 18,
                fontFamily: FONT_SERIF,
                fontSize: isShort ? 28 : 30,
                lineHeight: 1.38,
                position: "relative",
              }}
            >
              <span
                style={{
                  backgroundImage: `linear-gradient(90deg, rgba(255,228,56,0.92) ${hiProg * 100}%, transparent ${hiProg * 100}%)`,
                  padding: "2px 6px",
                  borderRadius: 4,
                  boxDecorationBreak: "clone",
                }}
              >
                &ldquo;{quote}&rdquo;
              </span>
            </div>
            {stampPop > 0.05 && (
              <div
                style={{
                  position: "absolute",
                  right: 28,
                  bottom: 24,
                  border: "5px solid #DC2626",
                  color: "#DC2626",
                  fontFamily: FONT_DISPLAY,
                  fontWeight: 900,
                  fontSize: 24,
                  padding: "6px 16px",
                  borderRadius: 10,
                  transform: `rotate(-8deg) scale(${stampPop})`,
                  opacity: Math.min(1, stampPop),
                }}
              >
                VERIFIED
              </div>
            )}
          </div>
        </div>
      );
    }

    // -----------------------------------------------------------------------
    // 5. TIMELINE STEPS WITH SHOOTING PROGRESS BEAM
    // -----------------------------------------------------------------------
    case "timeline_steps": {
      const title = String(d.location_tag || d.title || "TIMELINE").toUpperCase();
      const steps: Array<{ year?: string; text?: string }> = (d.milestones || d.steps || []).slice(0, 3);
      const beamPct = interpolate(frame, [8, Math.max(36, durFrames * 0.65)], [0, 100], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });

      return (
        <div style={{ ...safeStyle, top: isShort ? 310 : 250 }}>
          <div
            style={{
              backgroundColor: "rgba(10, 14, 24, 0.9)",
              border: `2px solid ${accent}99`,
              borderRadius: 26,
              padding: isShort ? "30px 30px" : "36px 46px",
              boxShadow: "0 16px 24px rgba(0,0,0,0.60)",
              transform: `translateY(${(1 - enter) * 40}px)`,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <AnimatedIcon name={scene.iconHint || "clock"} size={34} color={accent} />
              <div style={{ fontFamily: FONT_BODY, fontWeight: 900, fontSize: 24, letterSpacing: 2, color: YELLOW }}>
                {title}
              </div>
            </div>

            {!isShort && (
              <div style={{ position: "relative", height: 6, backgroundColor: "rgba(255,255,255,0.16)", borderRadius: 3, margin: "34px 12px 26px" }}>
                <div style={{ width: `${beamPct}%`, height: "100%", backgroundColor: YELLOW, borderRadius: 3, boxShadow: "0 0 18px rgba(255,214,10,0.7)" }} />
              </div>
            )}

            <div
              style={{
                display: "flex",
                flexDirection: isShort ? "column" : "row",
                gap: isShort ? 22 : 36,
                marginTop: isShort ? 24 : 0,
              }}
            >
              {steps.map((st, si) => {
                const sp = spring({
                  frame: Math.max(0, frame - 6 - si * 12),
                  fps,
                  config: { damping: 14, stiffness: 170 },
                });
                return (
                  <div
                    key={si}
                    style={{
                      flex: 1,
                      opacity: sp,
                      transform: `translateY(${(1 - sp) * 24}px)`,
                      display: "flex",
                      flexDirection: "column",
                      gap: 8,
                    }}
                  >
                    <div
                      style={{
                        fontFamily: FONT_DISPLAY,
                        fontWeight: 900,
                        fontSize: isShort ? 36 : 38,
                        color: YELLOW,
                      }}
                    >
                      {st.year || `0${si + 1}`}
                    </div>
                    <div
                      style={{
                        fontFamily: FONT_BODY,
                        fontWeight: 700,
                        fontSize: isShort ? 27 : 26,
                        lineHeight: 1.28,
                        color: "#F1F5F9",
                      }}
                    >
                      {st.text || ""}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      );
    }

    // -----------------------------------------------------------------------
    // 6. FLOATING 3D 3-STEP CAUSE -> EFFECT FLOW CARD
    // -----------------------------------------------------------------------
    case "floating_3d_card": {
      const tag = String(d.tag || "HOW IT WORKS").toUpperCase();
      const rawSteps: Array<{ label: string; text: string }> =
        d.flow_steps || [
          { label: "01 CAUSE", text: String(d.quote || "The trigger event") },
          { label: "02 EFFECT", text: "What actually changed" },
          { label: "03 RESULT", text: "Why it matters today" },
        ];
      return (
        <div style={{ ...safeStyle, top: isShort ? 290 : 210, perspective: "1200px" }}>
          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 12,
              backgroundColor: YELLOW,
              color: "#0C1018",
              padding: "8px 24px",
              borderRadius: 12,
              fontFamily: FONT_BODY,
              fontWeight: 900,
              fontSize: 22,
              letterSpacing: 1.5,
            }}
          >
            <AnimatedIcon name={scene.iconHint || "bolt"} size={26} color="#0C1018" />
            {tag}
          </div>

          <div
            style={{
              marginTop: 24,
              display: "flex",
              flexDirection: isShort ? "column" : "row",
              gap: isShort ? 18 : 28,
            }}
          >
            {rawSteps.slice(0, 3).map((st, si) => {
              const sp = spring({
                frame: Math.max(0, frame - si * 10),
                fps,
                config: { damping: 14, stiffness: 170 },
              });
              const col = si === 2 ? YELLOW : CYAN;
              return (
                <div
                  key={si}
                  style={{
                    flex: 1,
                    backgroundColor: "rgba(11, 16, 28, 0.90)",
                    border: `3px solid ${col}`,
                    borderRadius: 22,
                    padding: isShort ? "22px 26px" : "28px 30px",
                    boxShadow: "0 12px 22px rgba(0,0,0,0.55)",
                    opacity: sp,
                    transform: `translateY(${(1 - sp) * 30}px) rotateY(${floatRotY * 0.8}deg) rotateX(${floatRotX * 0.6}deg)`,
                  }}
                >
                  <div
                    style={{
                      display: "inline-block",
                      backgroundColor: col,
                      color: "#0B1018",
                      fontFamily: FONT_BODY,
                      fontWeight: 900,
                      fontSize: 19,
                      padding: "4px 14px",
                      borderRadius: 8,
                    }}
                  >
                    {st.label}
                  </div>
                  <div
                    style={{
                      marginTop: 14,
                      fontFamily: FONT_BODY,
                      fontWeight: 700,
                      fontSize: isShort ? 26 : 27,
                      lineHeight: 1.28,
                      color: "#F8FAFC",
                    }}
                  >
                    {st.text}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      );
    }

    // -----------------------------------------------------------------------
    // 7. SVG CALLOUT + RED CIRCLE HIGHLIGHT + CURVED ARROW
    // -----------------------------------------------------------------------
    case "svg_callout": {
      const tag = String(d.tag || "KEY TAKEAWAY").toUpperCase();
      const statement = String(d.statement || d.caption || "");
      return (
        <AbsoluteFill style={{ pointerEvents: "none" }}>
          <AnimatedCircleHighlight
            cx={isShort ? 490 : 1280}
            cy={isShort ? 560 : 470}
            rx={isShort ? 220 : 190}
            ry={isShort ? 130 : 145}
            width={width}
            height={height}
            color={RED}
            delayFrames={6}
          />
          <AnimatedCurvedArrow
            width={width}
            height={height}
            startX={isShort ? 180 : 880}
            startY={isShort ? 410 : 300}
            ctrlX={isShort ? 290 : 1040}
            ctrlY={isShort ? 360 : 250}
            endX={isShort ? 390 : 1140}
            endY={isShort ? 450 : 355}
            color={RED}
            delayFrames={12}
          />
          <div style={{ ...safeStyle, top: isShort ? 740 : 210, maxWidth: isShort ? "100%" : 720, perspective: "1200px" }}>
            <div
              style={{
                backgroundColor: "rgba(10, 14, 24, 0.90)",
                border: `3px solid ${accent}`,
                borderRadius: 24,
                padding: isShort ? "28px 32px" : "32px 38px",
                boxShadow: "0 14px 22px rgba(0,0,0,0.60)",
                transform: `scale(${0.86 + 0.14 * enter}) rotateY(${floatRotY}deg)`,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                <AnimatedIcon name={scene.iconHint || "warning"} size={34} color={YELLOW} />
                <span style={{ fontFamily: FONT_BODY, fontWeight: 900, fontSize: 22, letterSpacing: 2, color: YELLOW }}>
                  {tag}
                </span>
              </div>
              <div
                style={{
                  marginTop: 16,
                  fontFamily: FONT_DISPLAY,
                  fontWeight: 900,
                  fontSize: isShort ? 42 : 44,
                  lineHeight: 1.15,
                  color: "#FFFFFF",
                }}
              >
                {statement}
              </div>
            </div>
          </div>
        </AbsoluteFill>
      );
    }

    // -----------------------------------------------------------------------
    // 8. DEFAULT: B-ROLL + KINETIC HEADLINE & HIGHLIGHTER SWEEP
    // -----------------------------------------------------------------------
    case "broll_kinetic":
    default: {
      const badge = String(d.badge || d.location_or_year || scene.chapterLabel || "EXPLAINED").toUpperCase();
      const headline = String(d.headline || d.caption || "").toUpperCase();
      const hiWord = String(d.highlight_word || "").toUpperCase();
      const hiProg = interpolate(frame, [8, 24], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });

      if (!headline && !badge) return null;

      return (
        <div
          style={{
            ...safeStyle,
            top: isShort ? 300 : undefined,
            bottom: isShort ? undefined : 190,
            maxWidth: isShort ? "100%" : 1120,
          }}
        >
          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 12,
              backgroundColor: accent,
              color: "#0A0D14",
              padding: "9px 22px",
              borderRadius: 12,
              fontFamily: FONT_BODY,
              fontWeight: 900,
              fontSize: isShort ? 24 : 22,
              letterSpacing: 1.5,
              transform: `scale(${enter})`,
              transformOrigin: "left center",
              boxShadow: "0 8px 16px rgba(0,0,0,0.45)",
            }}
          >
            <AnimatedIcon name={scene.iconHint || "bolt"} size={24} color="#0A0D14" />
            {badge}
          </div>

          {headline && (
            <div
              style={{
                marginTop: 22,
                fontFamily: FONT_DISPLAY,
                fontWeight: 900,
                fontSize: isShort ? 66 : 62,
                lineHeight: 1.1,
                color: "#FFFFFF",
                textShadow: "0 6px 24px rgba(0,0,0,0.88), 0 3px 0 #0A0D14",
                transform: `translateY(${(1 - enter) * 36}px)`,
                opacity: enter,
              }}
            >
              {headline.split(/\s+/).map((tok, ti) => {
                const isHi = hiWord && tok.includes(hiWord);
                return (
                  <span
                    key={ti}
                    style={{
                      display: "inline-block",
                      marginRight: 14,
                      padding: isHi ? "2px 12px" : 0,
                      borderRadius: isHi ? 12 : 0,
                      background: isHi
                        ? `linear-gradient(90deg, ${YELLOW} ${hiProg * 100}%, transparent ${hiProg * 100}%)`
                        : undefined,
                      color: isHi && hiProg > 0.55 ? "#0A0D14" : "#FFFFFF",
                      textShadow: isHi && hiProg > 0.55 ? "none" : undefined,
                    }}
                  >
                    {tok}
                  </span>
                );
              })}
            </div>
          )}
        </div>
      );
    }
  }
};

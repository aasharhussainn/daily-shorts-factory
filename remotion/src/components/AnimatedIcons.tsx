import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";

export const AnimatedIcon: React.FC<{
  name: string;
  size?: number;
  color?: string;
  delayFrames?: number;
}> = ({ name, size = 44, color = "#FFD60A", delayFrames = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const pop = spring({
    frame: Math.max(0, frame - delayFrames),
    fps,
    config: { damping: 12, stiffness: 180, mass: 0.7 },
  });

  const drawProgress = interpolate(frame - delayFrames, [0, 18], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const strokeProps = {
    stroke: color,
    strokeWidth: 2.2,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    fill: "none",
    pathLength: 100,
    strokeDasharray: 100,
    strokeDashoffset: drawProgress * 100,
  };

  const key = (name || "bolt").toLowerCase();

  let paths: React.ReactNode;
  switch (key) {
    case "globe":
      paths = (
        <>
          <circle cx="12" cy="12" r="9.5" {...strokeProps} />
          <ellipse cx="12" cy="12" rx="4.5" ry="9.5" {...strokeProps} />
          <line x1="2.5" y1="12" x2="21.5" y2="12" {...strokeProps} />
          <path d="M4.2 7.5h15.6M4.2 16.5h15.6" {...strokeProps} />
        </>
      );
      break;
    case "brain":
      paths = (
        <>
          <path
            d="M9.5 4.5a3 3 0 0 0-3 3v.5A2.5 2.5 0 0 0 4.5 10.5c0 .9.5 1.7 1.2 2.1A2.7 2.7 0 0 0 6.5 17.5a2.8 2.8 0 0 0 3 2.5h1.5V4.5h-1.5Z"
            {...strokeProps}
          />
          <path
            d="M14.5 4.5a3 3 0 0 1 3 3v.5a2.5 2.5 0 0 1 2 2.5c0 .9-.5 1.7-1.2 2.1a2.7 2.7 0 0 1-.8 4.9 2.8 2.8 0 0 1-3 2.5H13V4.5h1.5Z"
            {...strokeProps}
          />
          <path d="M9.5 11.5h1.5M13 14.5h1.5" {...strokeProps} />
        </>
      );
      break;
    case "chart":
      paths = (
        <>
          <path d="M3.5 19.5h17" {...strokeProps} />
          <rect x="5" y="12.5" width="3.2" height="7" rx="0.8" {...strokeProps} />
          <rect x="10.4" y="8.5" width="3.2" height="11" rx="0.8" {...strokeProps} />
          <rect x="15.8" y="4.5" width="3.2" height="15" rx="0.8" {...strokeProps} />
        </>
      );
      break;
    case "warning":
      paths = (
        <>
          <path d="M12 3.5 2.8 19.5h18.4L12 3.5Z" {...strokeProps} />
          <line x1="12" y1="9.5" x2="12" y2="14" {...strokeProps} />
          <circle cx="12" cy="17" r="0.8" fill={color} />
        </>
      );
      break;
    case "clock":
      paths = (
        <>
          <circle cx="12" cy="12" r="9" {...strokeProps} />
          <path d="M12 7v5.2l3.6 2.1" {...strokeProps} />
        </>
      );
      break;
    case "rocket":
      paths = (
        <>
          <path
            d="M14.5 4.2C17.8 3.6 20 4 20 4s.4 2.2-.2 5.5c-.6 3.1-3.8 6.4-6.8 8.3l-4.8-4.8c1.9-3 5.2-6.2 8.3-6.8Z"
            {...strokeProps}
          />
          <path d="M8.2 13 4.5 12.2 6.8 9.2M13 17.8l.8 3.7 3-2.3" {...strokeProps} />
          <circle cx="14.2" cy="9.8" r="1.4" {...strokeProps} />
          <path d="M6.2 17.8c-1 .9-1.7 2.2-1.7 2.2s1.3-.7 2.2-1.7" {...strokeProps} />
        </>
      );
      break;
    case "shield":
      paths = (
        <>
          <path d="M12 3 4.5 6.2v5.6c0 4.6 3.2 8.2 7.5 9.5 4.3-1.3 7.5-4.9 7.5-9.5V6.2L12 3Z" {...strokeProps} />
          <path d="m8.8 12.2 2.2 2.3 4.4-4.7" {...strokeProps} />
        </>
      );
      break;
    case "money":
      paths = (
        <>
          <circle cx="12" cy="12" r="9.2" {...strokeProps} />
          <path d="M14.8 8.8c0-1.2-1.3-2-2.8-2s-2.8.8-2.8 2 1.1 1.8 2.8 2.2 2.8 1 2.8 2.3-1.3 2.2-2.8 2.2-2.8-.9-2.8-2.1" {...strokeProps} />
          <line x1="12" y1="5.2" x2="12" y2="18.8" {...strokeProps} />
        </>
      );
      break;
    case "search":
      paths = (
        <>
          <circle cx="10.8" cy="10.8" r="6.3" {...strokeProps} />
          <line x1="15.5" y1="15.5" x2="20" y2="20" {...strokeProps} />
        </>
      );
      break;
    case "arrow_up":
      paths = (
        <>
          <path d="M4 17.5 9.5 12l3.8 3.6L20 7.5" {...strokeProps} />
          <path d="M14.8 7.5H20v5.2" {...strokeProps} />
        </>
      );
      break;
    case "eye":
      paths = (
        <>
          <path d="M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12Z" {...strokeProps} />
          <circle cx="12" cy="12" r="2.8" {...strokeProps} />
        </>
      );
      break;
    case "bolt":
    default:
      paths = (
        <path
          d="M13 2.8 5.2 13.5h5.6l-1.2 7.7 9.2-11.2h-5.8l1-7.2Z"
          {...strokeProps}
        />
      );
      break;
  }

  return (
    <div
      style={{
        width: size,
        height: size,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        transform: `scale(${Math.max(0, pop)})`,
        flexShrink: 0,
      }}
    >
      <svg width={size} height={size} viewBox="0 0 24 24">
        {paths}
      </svg>
    </div>
  );
};

export const AnimatedCurvedArrow: React.FC<{
  width?: number;
  height?: number;
  color?: string;
  startX: number;
  startY: number;
  ctrlX: number;
  ctrlY: number;
  endX: number;
  endY: number;
  strokeWidth?: number;
  delayFrames?: number;
  durationFrames?: number;
}> = ({
  width = 1920,
  height = 1080,
  color = "#FF2A2A",
  startX,
  startY,
  ctrlX,
  ctrlY,
  endX,
  endY,
  strokeWidth = 10,
  delayFrames = 0,
  durationFrames = 18,
}) => {
  const frame = useCurrentFrame();
  const progress = interpolate(
    frame - delayFrames,
    [0, durationFrames],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  if (progress <= 0.01) return null;

  const angle = Math.atan2(endY - ctrlY, endX - ctrlX);
  const headLen = strokeWidth * 3.1;
  const a1 = angle + Math.PI * 0.78;
  const a2 = angle - Math.PI * 0.78;
  const tip = `${endX},${endY}`;
  const w1 = `${endX + Math.cos(a1) * headLen},${endY + Math.sin(a1) * headLen}`;
  const w2 = `${endX + Math.cos(a2) * headLen},${endY + Math.sin(a2) * headLen}`;

  const d = `M ${startX} ${startY} Q ${ctrlX} ${ctrlY} ${endX} ${endY}`;
  const headOpacity = interpolate(progress, [0.65, 0.9], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
    >
      <path
        d={d}
        fill="none"
        stroke="rgba(0,0,0,0.65)"
        strokeWidth={strokeWidth + 6}
        strokeLinecap="round"
        pathLength={100}
        strokeDasharray={100}
        strokeDashoffset={(1 - progress) * 100}
      />
      <path
        d={d}
        fill="none"
        stroke={color}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        pathLength={100}
        strokeDasharray={100}
        strokeDashoffset={(1 - progress) * 100}
      />
      <polygon
        points={`${tip} ${w1} ${w2}`}
        fill={color}
        stroke="#0A0C12"
        strokeWidth={3}
        opacity={headOpacity}
      />
    </svg>
  );
};

export const AnimatedCircleHighlight: React.FC<{
  cx: number;
  cy: number;
  rx: number;
  ry: number;
  width?: number;
  height?: number;
  color?: string;
  strokeWidth?: number;
  delayFrames?: number;
  durationFrames?: number;
}> = ({
  cx,
  cy,
  rx,
  ry,
  width = 1920,
  height = 1080,
  color = "#FF2A2A",
  strokeWidth = 8,
  delayFrames = 0,
  durationFrames = 22,
}) => {
  const frame = useCurrentFrame();
  const progress = interpolate(
    frame - delayFrames,
    [0, durationFrames],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  if (progress <= 0.01) return null;

  // Hand-drawn organic marker loop slightly overlapping start/end
  const d = `M ${cx - rx * 0.98} ${cy - ry * 0.12}
    C ${cx - rx * 1.05} ${cy - ry * 1.02}, ${cx + rx * 0.92} ${cy - ry * 1.12}, ${cx + rx * 1.02} ${cy - ry * 0.06}
    C ${cx + rx * 1.08} ${cy + ry * 0.96}, ${cx - rx * 0.88} ${cy + ry * 1.14}, ${cx - rx * 0.94} ${cy + ry * 0.08}
    C ${cx - rx * 0.98} ${cy - ry * 0.34}, ${cx - rx * 0.72} ${cy - ry * 0.65}, ${cx - rx * 0.56} ${cy - ry * 0.78}`;

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
    >
      <path
        d={d}
        fill="none"
        stroke="rgba(0,0,0,0.6)"
        strokeWidth={strokeWidth + 6}
        strokeLinecap="round"
        pathLength={100}
        strokeDasharray={100}
        strokeDashoffset={(1 - progress) * 100}
      />
      <path
        d={d}
        fill="none"
        stroke={color}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        pathLength={100}
        strokeDasharray={100}
        strokeDashoffset={(1 - progress) * 100}
      />
    </svg>
  );
};

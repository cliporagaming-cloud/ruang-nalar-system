import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { RN_PALETTE } from '../theme/tokens';

interface BackgroundSystemProps {
  navy?: string;
  teal?: string;
  amber?: string;
  isShort?: boolean;
}

export const BackgroundSystem: React.FC<BackgroundSystemProps> = ({
  navy = RN_PALETTE.navy,
  teal = RN_PALETTE.teal,
  amber = RN_PALETTE.amber,
  isShort = false,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();

  const driftX = interpolate(frame, [0, Math.max(1, durationInFrames)], [-25, 25]);
  const driftY = interpolate(frame, [0, Math.max(1, durationInFrames)], [15, -15]);

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 20% 20%, ${teal}38 0%, ${navy} 62%, ${RN_PALETTE.navyDeep} 100%)`,
        overflow: 'hidden',
      }}
    >
      {/* Subtle deterministic geometric grid */}
      <svg
        width="100%"
        height="100%"
        style={{ position: 'absolute', inset: 0, opacity: 0.08 }}
      >
        <defs>
          <pattern id="rn-grid" width="80" height="80" patternUnits="userSpaceOnUse">
            <path d="M 80 0 L 0 0 0 80" fill="none" stroke={RN_PALETTE.ivory} strokeWidth="1" />
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="url(#rn-grid)" />
      </svg>

      {/* Ambient flat vector geometry */}
      <div
        style={{
          position: 'absolute',
          right: isShort ? -140 : -90,
          top: isShort ? 120 : -80,
          width: isShort ? 520 : 620,
          height: isShort ? 520 : 620,
          borderRadius: '50%',
          border: `2px solid ${teal}66`,
          transform: `translate(${driftX}px, ${driftY}px)`,
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: isShort ? -160 : -110,
          bottom: isShort ? 260 : -130,
          width: isShort ? 440 : 520,
          height: isShort ? 440 : 520,
          borderRadius: '50%',
          border: `2px dashed ${amber}33`,
          transform: `translate(${-driftX}px, ${-driftY}px)`,
        }}
      />
    </AbsoluteFill>
  );
};

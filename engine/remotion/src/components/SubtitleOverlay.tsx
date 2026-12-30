import React from 'react';
import { useCurrentFrame, useVideoConfig } from 'remotion';
import type { SubtitleSegment } from '../types/scenePlan';
import { RN_FONTS, RN_PALETTE } from '../theme/tokens';

interface SubtitleOverlayProps {
  subtitles?: SubtitleSegment[];
  isShort: boolean;
}

export const SubtitleOverlay: React.FC<SubtitleOverlayProps> = ({ subtitles = [], isShort }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const currentSec = frame / fps;

  const active = subtitles.find((s) => currentSec >= s.start && currentSec <= s.end);
  if (!active || !active.text) {
    return null;
  }

  return (
    <div
      style={{
        position: 'absolute',
        left: isShort ? 76 : 160,
        right: isShort ? 76 : 160,
        bottom: isShort ? 360 : 54,
        display: 'flex',
        justifyContent: 'center',
        pointerEvents: 'none',
      }}
    >
      <div
        style={{
          backgroundColor: 'rgba(11, 17, 32, 0.88)',
          border: `2px solid ${RN_PALETTE.amber}`,
          borderRadius: 16,
          padding: isShort ? '18px 26px' : '14px 28px',
          maxWidth: isShort ? 900 : 1280,
          textAlign: 'center',
          boxShadow: '0 8px 24px rgba(0,0,0,0.45)',
        }}
      >
        <span
          style={{
            color: RN_PALETTE.ivory,
            fontFamily: RN_FONTS.body,
            fontSize: isShort ? 36 : 32,
            fontWeight: 700,
            lineHeight: 1.35,
          }}
        >
          {active.text}
        </span>
      </div>
    </div>
  );
};

import React from 'react';
import { AbsoluteFill, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from 'remotion';
import type { SceneItem } from '../types/scenePlan';
import { RN_FONTS, RN_PALETTE, SAFE_AREA } from '../theme/tokens';
import { VectorVisuals } from './VectorVisuals';

interface SceneRendererProps {
  scene: SceneItem;
  isShort: boolean;
  sceneIndex: number;
  totalScenes: number;
}

export const SceneRenderer: React.FC<SceneRendererProps> = ({
  scene,
  isShort,
  sceneIndex,
  totalScenes,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: { damping: 18, stiffness: 120 },
  });

  const fadeOut = interpolate(
    frame,
    [Math.max(0, durationInFrames - 8), durationInFrames],
    [1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
  );

  let transformStyle = 'none';
  if (scene.transition === 'slide_up') {
    const ty = interpolate(enter, [0, 1], [36, 0]);
    transformStyle = `translateY(${ty}px)`;
  } else if (scene.transition === 'slide_left') {
    const tx = interpolate(enter, [0, 1], [48, 0]);
    transformStyle = `translateX(${tx}px)`;
  } else if (scene.transition === 'scale') {
    const sc = interpolate(enter, [0, 1], [0.94, 1]);
    transformStyle = `scale(${sc})`;
  }

  const opacity = Math.min(enter, fadeOut);
  const accent = scene.accent_color || RN_PALETTE.amber;
  const safe = isShort ? SAFE_AREA.short : SAFE_AREA.long;

  return (
    <AbsoluteFill
      style={{
        paddingTop: safe.top,
        paddingBottom: safe.bottom,
        paddingLeft: safe.horizontal,
        paddingRight: safe.horizontal,
        opacity,
        transform: transformStyle,
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
      }}
    >
      {/* Top editorial header bar */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 12,
            backgroundColor: RN_PALETTE.navyCard,
            border: `1.5px solid ${accent}`,
            borderRadius: 999,
            padding: '10px 22px',
          }}
        >
          <span
            style={{
              width: 10,
              height: 10,
              borderRadius: '50%',
              backgroundColor: accent,
              display: 'inline-block',
            }}
          />
          <span
            style={{
              color: RN_PALETTE.ivory,
              fontFamily: RN_FONTS.heading,
              fontSize: isShort ? 22 : 20,
              fontWeight: 800,
              letterSpacing: 1.5,
            }}
          >
            RUANG NALAR • {scene.beat.toUpperCase()}
          </span>
        </div>

        <span
          style={{
            color: RN_PALETTE.ivoryMuted,
            fontFamily: RN_FONTS.mono,
            fontSize: isShort ? 22 : 20,
            fontWeight: 700,
          }}
        >
          {sceneIndex + 1}/{totalScenes}
        </span>
      </div>

      {/* Main layout: vertical stack on Short (9:16), balanced 2-column on Long (16:9) */}
      <div
        style={{
          flex: 1,
          display: 'flex',
          flexDirection: isShort ? 'column' : 'row',
          alignItems: 'center',
          justifyContent: isShort ? 'center' : 'space-between',
          gap: isShort ? 44 : 64,
          marginTop: isShort ? 20 : 0,
        }}
      >
        <div
          style={{
            flex: isShort ? undefined : 1.15,
            display: 'flex',
            flexDirection: 'column',
            gap: 24,
            textAlign: isShort ? 'center' : 'left',
            alignItems: isShort ? 'center' : 'flex-start',
          }}
        >
          <div
            style={{
              width: 96,
              height: 6,
              borderRadius: 3,
              backgroundColor: accent,
            }}
          />
          <h1
            style={{
              margin: 0,
              color: RN_PALETTE.ivory,
              fontFamily: RN_FONTS.heading,
              fontSize: isShort ? 62 : 68,
              fontWeight: 800,
              lineHeight: 1.18,
              maxWidth: isShort ? 900 : 920,
            }}
          >
            {scene.headline}
          </h1>
          {scene.subheadline && (
            <p
              style={{
                margin: 0,
                color: RN_PALETTE.ivoryMuted,
                fontFamily: RN_FONTS.body,
                fontSize: isShort ? 34 : 32,
                lineHeight: 1.42,
                maxWidth: isShort ? 860 : 840,
              }}
            >
              {scene.subheadline}
            </p>
          )}
        </div>

        <div
          style={{
            flex: isShort ? undefined : 0.85,
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'center',
            alignItems: 'center',
            gap: 18,
          }}
        >
          {scene.visual_asset_file ? (
            <div
              style={{
                width: isShort ? 460 : 520,
                height: isShort ? 380 : 420,
                borderRadius: 24,
                border: `3px solid ${accent}`,
                backgroundColor: RN_PALETTE.navyCard,
                overflow: 'hidden',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <Img
                src={staticFile(scene.visual_asset_file)}
                style={{
                  width: '100%',
                  height: '100%',
                  objectFit: 'contain',
                }}
              />
            </div>
          ) : (
            <VectorVisuals
              visualType={scene.visual_type}
              labels={scene.diagram_labels}
              accentColor={accent}
              size={isShort ? 460 : 520}
            />
          )}
        </div>
      </div>

      {/* Footer brand anchor */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          borderTop: `1px solid rgba(243, 235, 221, 0.16)`,
          paddingTop: 18,
        }}
      >
        <span
          style={{
            color: RN_PALETTE.ivoryMuted,
            fontFamily: RN_FONTS.body,
            fontSize: isShort ? 22 : 20,
          }}
        >
          ruangnalar.id • Psikologi Sehari-hari Berbasis Bukti
        </span>
        <span
          style={{
            color: accent,
            fontFamily: RN_FONTS.mono,
            fontSize: isShort ? 20 : 18,
            fontWeight: 700,
          }}
        >
          {scene.scene_id}
        </span>
      </div>
    </AbsoluteFill>
  );
};

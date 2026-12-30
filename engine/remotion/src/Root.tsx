import React from 'react';
import { Composition } from 'remotion';
import type { ScenePlanProps } from './types/scenePlan';
import { defaultLongProps, defaultShortProps } from './data/defaultProps';
import { RNLong } from './compositions/RNLong';
import { RNShort } from './compositions/RNShort';

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="RNLong"
        component={RNLong as unknown as React.FC<Record<string, unknown>>}
        durationInFrames={Math.round(defaultLongProps.duration_seconds * 30)}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultLongProps as unknown as Record<string, unknown>}
        calculateMetadata={({ props }) => {
          const p = props as unknown as ScenePlanProps;
          const fps = p.fps || 30;
          const duration = p.duration_seconds || 12;
          return {
            durationInFrames: Math.max(30, Math.round(duration * fps)),
            fps,
            width: p.width || 1920,
            height: p.height || 1080,
          };
        }}
      />
      <Composition
        id="RNShort"
        component={RNShort as unknown as React.FC<Record<string, unknown>>}
        durationInFrames={Math.round(defaultShortProps.duration_seconds * 30)}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={defaultShortProps as unknown as Record<string, unknown>}
        calculateMetadata={({ props }) => {
          const p = props as unknown as ScenePlanProps;
          const fps = p.fps || 30;
          const duration = p.duration_seconds || 52;
          return {
            durationInFrames: Math.max(30, Math.round(duration * fps)),
            fps,
            width: p.width || 1080,
            height: p.height || 1920,
          };
        }}
      />
    </>
  );
};

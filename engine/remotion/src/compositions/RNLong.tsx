import React from 'react';
import { AbsoluteFill, Audio, Sequence, staticFile, useVideoConfig } from 'remotion';
import type { ScenePlanProps } from '../types/scenePlan';
import { BackgroundSystem } from '../components/BackgroundSystem';
import { SceneRenderer } from '../components/SceneRenderer';
import { SubtitleOverlay } from '../components/SubtitleOverlay';

export const RNLong: React.FC<ScenePlanProps> = (props) => {
  const { fps } = useVideoConfig();
  const scenes = props.scenes || [];

  return (
    <AbsoluteFill>
      <BackgroundSystem
        navy={props.palette?.navy}
        teal={props.palette?.teal}
        amber={props.palette?.amber}
        isShort={false}
      />

      {props.audioFile ? <Audio src={staticFile(props.audioFile)} volume={props.voiceGain ?? 1} /> : null}
      {props.bgMusicFile ? <Audio src={staticFile(props.bgMusicFile)} volume={props.bgMusicGain ?? 0.14} loop /> : null}

      {scenes.map((scene, index) => {
        const from = Math.max(0, Math.round(scene.start * fps));
        const durationInFrames = Math.max(1, Math.round((scene.end - scene.start) * fps));
        return (
          <Sequence key={scene.scene_id} from={from} durationInFrames={durationInFrames}>
            <SceneRenderer
              scene={scene}
              isShort={false}
              sceneIndex={index}
              totalScenes={scenes.length}
            />
          </Sequence>
        );
      })}

      <SubtitleOverlay subtitles={props.subtitles} isShort={false} />
    </AbsoluteFill>
  );
};

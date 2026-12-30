export type VisualType =
  | 'kinetic_title'
  | 'thought_loop'
  | 'balance_scale'
  | 'emotion_wave'
  | 'boundary_circles'
  | 'step_ladder'
  | 'comparison_cards'
  | 'mind_network'
  | 'cta_card';

export type TransitionType = 'fade' | 'slide_up' | 'slide_left' | 'scale' | 'none';

export interface SceneItem {
  scene_id: string;
  start: number;
  end: number;
  beat: string;
  headline: string;
  subheadline?: string;
  narration?: string;
  visual_type: VisualType;
  diagram_labels?: string[];
  transition?: TransitionType;
  accent_color?: string;
  visual_asset_id?: string | null;
  visual_asset_file?: string | null;
}

export interface SubtitleSegment {
  start: number;
  end: number;
  text: string;
}

export interface ScenePlanProps {
  schema_version: string;
  content_id: string;
  format: 'long' | 'short';
  title?: string;
  fps: number;
  width: number;
  height: number;
  duration_seconds: number;
  audio_duration_seconds?: number | null;
  audioFile?: string | null;
  bg_music_asset_id?: string | null;
  bgMusicFile?: string | null;
  voiceGain?: number;
  bgMusicGain?: number;
  palette?: {
    navy?: string;
    teal?: string;
    ivory?: string;
    amber?: string;
  };
  subtitles?: SubtitleSegment[];
  scenes: SceneItem[];
}

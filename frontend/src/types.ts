export interface UserInfo {
  id?: number;
  user_id?: number;
  username: string;
  role: 'owner' | 'admin' | 'editor' | 'viewer' | string;
}

export interface ContentItem {
  content_id: string;
  topic_id?: number | null;
  format: 'long' | 'short';
  parent_long_id?: string | null;
  parent_long_url?: string | null;
  title: string;
  state: string;
  pillar: string;
  target_duration_seconds: number;
  actual_audio_duration_seconds?: number | null;
  actual_video_duration_seconds?: number | null;
  current_version_hash: string;
  approved_version_hash: string;
  qc_status: 'PENDING' | 'PASS' | 'WARNING' | 'FAIL';
  qc_warnings_acknowledged: number;
  scheduled_for?: string | null;
  published_url?: string | null;
  cover_brief?: Record<string, any>;
  created_at: string;
  updated_at: string;
}

export interface TopicItem {
  id: number;
  title: string;
  premise: string;
  audience_problem: string;
  psychological_concept: string;
  story_angle: string;
  key_message: string;
  pillar: string;
  relevance_score: number;
  novelty_score: number;
  total_score: number;
  duplicate_similarity: number;
  duplicate_of_topic_id?: number | null;
  status: string;
  outline: Array<{ beat: string; summary: string }>;
  suggested_shorts: Array<{ angle: string; hook: string }>;
  cover_brief?: Record<string, any>;
  references: Array<{
    id: number;
    claim_text: string;
    source_title: string;
    publisher: string;
    published_date?: string | null;
    url: string;
    verification_status: string;
  }>;
}

export interface ProjectAssetLink {
  link_id: number;
  role: string;
  asset_id: string;
  category: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  is_missing: number;
}

export interface ContentDetail {
  item: ContentItem;
  latest_script: {
    id: number;
    version_no: number;
    script_text: string;
    hook_text: string;
    cta_text: string;
    estimated_duration_seconds: number;
    created_at: string;
  } | null;
  script_revisions: Array<{ version_no: number; created_at: string; revision_note: string; script_text?: string }>;
  latest_scene_plan: { version_no: number; plan_hash: string; plan: any } | null;
  latest_audio: {
    id: number;
    asset_id: string;
    filename: string;
    source_type: string;
    duration_seconds: number;
    sample_rate: number;
    channels: number;
    codec: string;
    normalized: number;
    waveform_peaks_json: string;
    script_consistency_status: string;
    script_consistency_notes: string;
  } | null;
  latest_subtitle: {
    id: number;
    alignment_status: string;
    srt_text: string;
    segments_json: string;
  } | null;
  latest_render: {
    id: number;
    composition: string;
    status: string;
    progress_pct: number;
    output_asset_id?: string | null;
    output_path: string;
    error_message: string;
  } | null;
  latest_qc: {
    id: number;
    overall_status: 'PASS' | 'WARNING' | 'FAIL';
    checks: Array<{ category: string; name: string; status: string; detail: string }>;
  } | null;
  platform_metadata: Array<{
    platform: string;
    title: string;
    description_or_caption: string;
    tags: string[];
    hashtags: string[];
    pinned_comment_draft: string;
    story_poll: { question?: string; options?: string[] };
    cover_asset_id?: string | null;
  }>;
  approvals: Array<{
    id: number;
    decision: string;
    approved_version_hash: string;
    reviewer: string;
    reviewer_note: string;
    invalidated: number;
    invalidated_reason: string;
    created_at: string;
  }>;
  state_history: Array<{ from_state: string; to_state: string; actor: string; reason: string; created_at: string }>;
  references: any[];
  short_candidates: Array<{
    id: number;
    candidate_code: string;
    source_start_seconds: number | null;
    source_end_seconds: number | null;
    timestamps_verified: number;
    hook: string;
    context: string;
    core_point: string;
    payoff: string;
    cta: string;
    child_short_content_id: string | null;
  }>;
  manual_tasks: any[];
  project_assets: ProjectAssetLink[];
}

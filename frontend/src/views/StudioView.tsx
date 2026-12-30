import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { ContentDetail, ContentItem } from '../types';

interface StudioViewProps {
  items: ContentItem[];
  selectedId: string | null;
  canEdit: boolean;
  onSelectId: (id: string) => void;
  onRefresh: () => Promise<void>;
  onNavigate: (tab: string) => void;
  onError: (msg: string) => void;
}

const MANDATORY_CTA =
  'Pembahasan lengkapnya ada di link pin komentar. Klik link yang sudah kami sematkan di komentar.';

export const StudioView: React.FC<StudioViewProps> = ({
  items,
  selectedId,
  canEdit,
  onSelectId,
  onRefresh,
  onNavigate,
  onError,
}) => {
  const [detail, setDetail] = useState<ContentDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [formatFilter, setFormatFilter] = useState<'all' | 'long' | 'short'>('all');
  const [availableAssets, setAvailableAssets] = useState<any[]>([]);
  const [audioAssets, setAudioAssets] = useState<any[]>([]);
  const [linkAssetId, setLinkAssetId] = useState('');
  const [linkRole, setLinkRole] = useState('visual_reference');

  const [bgMusicAssetId, setBgMusicAssetId] = useState('');
  const [voiceGain, setVoiceGain] = useState('1.0');
  const [bgMusicGain, setBgMusicGain] = useState('0.14');
  const [workerMode, setWorkerMode] = useState('cloud_worker');

  const [scriptText, setScriptText] = useState('');
  const [hookText, setHookText] = useState('');
  const [ctaText, setCtaText] = useState('');
  const [newTitle, setNewTitle] = useState('');
  const [newFormat, setNewFormat] = useState<'long' | 'short'>('long');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  const [editPlatform, setEditPlatform] = useState('youtube');
  const [metaTitle, setMetaTitle] = useState('');
  const [metaBody, setMetaBody] = useState('');
  const [metaPinned, setMetaPinned] = useState('');
  const [metaHashtags, setMetaHashtags] = useState('');

  const filteredItems = items.filter((it) => (formatFilter === 'all' ? true : it.format === formatFilter));

  const syncMetaDraft = (d: ContentDetail, plat: string) => {
    const m = d.platform_metadata.find((x) => x.platform === plat);
    setMetaTitle(m?.title || '');
    setMetaBody(m?.description_or_caption || '');
    setMetaPinned(m?.pinned_comment_draft || '');
    setMetaHashtags((m?.hashtags || []).join(' '));
  };

  const loadDetail = async (cid: string) => {
    setLoadingDetail(true);
    try {
      const [d, assetRes] = await Promise.all([
        api.get<ContentDetail>(`/content/${cid}`),
        api.get<{ items: any[] }>('/assets'),
      ]);
      setDetail(d);
      const allAst = assetRes.items || [];
      const vis = allAst.filter((a) => a.category === 'image' || a.category === 'cover');
      const aud = allAst.filter((a) => a.category === 'audio');
      setAvailableAssets(vis);
      setAudioAssets(aud);
      if (vis.length > 0 && !linkAssetId) setLinkAssetId(vis[0].asset_id);
      const plan = d.latest_scene_plan?.plan;
      setBgMusicAssetId(plan?.bg_music_asset_id || '');
      setVoiceGain(String(plan?.voiceGain ?? 1.0));
      setBgMusicGain(String(plan?.bgMusicGain ?? 0.14));
      setScriptText(d.latest_script?.script_text || '');
      setHookText(d.latest_script?.hook_text || '');
      setCtaText(
        d.latest_script?.cta_text ||
          (d.item.format === 'short'
            ? MANDATORY_CTA
            : 'Bagaimana pengalamanmu? Bagikan di kolom komentar.')
      );
      syncMetaDraft(d, editPlatform);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setLoadingDetail(false);
    }
  };

  useEffect(() => {
    if (selectedId) {
      loadDetail(selectedId);
    } else if (filteredItems.length > 0) {
      onSelectId(filteredItems[0].content_id);
    } else {
      setDetail(null);
    }
  }, [selectedId, items.length]);

  const createQuickContent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newTitle.trim().length < 5) {
      onError('Judul konten baru minimal 5 karakter.');
      return;
    }
    setBusy(true);
    setNotice('');
    try {
      const created = await api.post<ContentDetail>('/content', {
        title: newTitle.trim(),
        format: newFormat,
      });
      setNewTitle('');
      await onRefresh();
      onSelectId(created.item.content_id);
      setNotice(`Proyek ${created.item.content_id} dibuat.`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const runAction = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(true);
    setNotice('');
    try {
      await fn();
      if (selectedId) await loadDetail(selectedId);
      await onRefresh();
      setNotice(`${label} berhasil.`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleAudioUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !selectedId) return;
    const fd = new FormData();
    fd.append('file', file);
    fd.append('source_type', 'google_ai_studio_manual');
    await runAction('Upload & Probe Audio', () => api.upload(`/content/${selectedId}/audio/upload`, fd));
  };

  const peaks: number[] = (() => {
    try {
      return detail?.latest_audio ? JSON.parse(detail.latest_audio.waveform_peaks_json || '[]') : [];
    } catch {
      return [];
    }
  })();

  return (
    <div>
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
          <h3 style={{ marginBottom: 0 }}>Studio Produksi (Long 16:9 &amp; Shorts 9:16)</h3>
          <div className="segmented">
            <button className={`seg-btn ${formatFilter === 'all' ? 'active' : ''}`} onClick={() => setFormatFilter('all')}>
              Semua
            </button>
            <button className={`seg-btn ${formatFilter === 'long' ? 'active' : ''}`} onClick={() => setFormatFilter('long')}>
              Long 16:9
            </button>
            <button className={`seg-btn ${formatFilter === 'short' ? 'active' : ''}`} onClick={() => setFormatFilter('short')}>
              Shorts 9:16
            </button>
          </div>
        </div>
        {!canEdit && <div className="alert">Mode baca-saja (`viewer`): editing &amp; render dinonaktifkan.</div>}
        <form onSubmit={createQuickContent} className="grid-2">
          <div className="field">
            <label>Judul Konten Baru</label>
            <input
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="Judul video Long/Short baru"
              disabled={!canEdit}
            />
          </div>
          <div className="field">
            <label>Format</label>
            <div style={{ display: 'flex', gap: 8 }}>
              <select value={newFormat} onChange={(e) => setNewFormat(e.target.value as 'long' | 'short')} disabled={!canEdit}>
                <option value="long">Long (16:9 • 10-20 menit)</option>
                <option value="short">Short (9:16 • 45-60 detik)</option>
              </select>
              <button className="btn btn-primary" type="submit" disabled={!canEdit || busy}>Buat</button>
            </div>
          </div>
        </form>

        <div className="field" style={{ marginTop: 8 }}>
          <label>Proyek Aktif ({filteredItems.length})</label>
          {filteredItems.length === 0 ? (
            <div className="empty-state">Belum ada proyek pada filter ini. Buat proyek baru di atas atau pilih dari Director.</div>
          ) : (
            <select value={selectedId || ''} onChange={(e) => onSelectId(e.target.value)}>
              {filteredItems.map((it) => (
                <option key={it.content_id} value={it.content_id}>
                  [{it.format.toUpperCase()}] {it.content_id} — {it.title} ({it.state})
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      {notice && <div className="alert alert-success">{notice}</div>}
      {loadingDetail && <div className="alert">Memuat detail proyek &amp; aset dari backend...</div>}

      {detail && (
        <>
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
              <div>
                <h2 style={{ marginBottom: 4 }}>{detail.item.title}</h2>
                <div className="mono muted">
                  ID: {detail.item.content_id} | Format: {detail.item.format.toUpperCase()} | State: {detail.item.state} | QC: {detail.item.qc_status}
                </div>
                {detail.item.cover_brief?.visual_style && (
                  <div className="muted" style={{ marginTop: 6 }}>
                    <strong>Cover Brief:</strong> {detail.item.cover_brief.visual_style}
                  </div>
                )}
              </div>
              <div className="btn-row">
                <button className="btn" onClick={() => selectedId && loadDetail(selectedId)}>Refresh Detail</button>
                <button className="btn btn-primary" onClick={() => onNavigate('approval')}>Ke Approval</button>
              </div>
            </div>
          </div>

          {/* 1. Script & Scene Plan & Project Visual Assets */}
          <div className="card">
            <h3>1. Naskah, Revisi ({detail.script_revisions.length} versi) &amp; Scene Plan</h3>
            <div className="field">
              <label>Hook Pembuka</label>
              <input value={hookText} onChange={(e) => setHookText(e.target.value)} disabled={!canEdit} />
            </div>
            <div className="field">
              <label>Naskah Lisan Bahasa Indonesia</label>
              <textarea rows={6} value={scriptText} onChange={(e) => setScriptText(e.target.value)} disabled={!canEdit} />
            </div>
            <div className="field">
              <label>CTA (Wajib untuk Shorts &amp; Ajakan Komentar Long)</label>
              <input value={ctaText} onChange={(e) => setCtaText(e.target.value)} disabled={!canEdit} />
            </div>
            <div className="btn-row">
              {detail.item.format === 'long' && (
                <button
                  className="btn"
                  disabled={!canEdit || busy}
                  onClick={() =>
                    runAction('Generate Draft Naskah Long 12 Menit', () =>
                      api.post(`/content/${detail.item.content_id}/scripts/generate-draft`, { target_minutes: 12 })
                    )
                  }
                >
                  Generate Draft Long (Rp0)
                </button>
              )}
              <button
                className="btn btn-primary"
                disabled={!canEdit || busy || !scriptText.trim()}
                onClick={() =>
                  runAction('Simpan Revisi Naskah', () =>
                    api.post(`/content/${detail.item.content_id}/scripts`, {
                      script_text: scriptText,
                      hook_text: hookText,
                      cta_text: ctaText,
                      revision_note: 'Manual edit from Studio',
                    })
                  )
                }
              >
                Simpan Revisi Naskah
              </button>
              <button
                className="btn btn-teal"
                disabled={!canEdit || busy}
                onClick={() =>
                  runAction('Generate Scene Plan 2D', () =>
                    api.post(`/content/${detail.item.content_id}/scene-plan/generate`, {})
                  )
                }
              >
                Generate Scene Plan 2D
              </button>
            </div>

            {detail.script_revisions.length > 0 && (
              <div className="muted" style={{ marginTop: 10 }}>
                <strong>Riwayat Revisi:</strong>{' '}
                {detail.script_revisions.slice(0, 4).map((r) => `v${r.version_no} (${r.revision_note || 'edit'})`).join(' • ')}
              </div>
            )}

            <div className="list-item" style={{ marginTop: 12 }}>
              <h4>Aset Visual Proyek untuk Remotion ({detail.project_assets?.length || 0})</h4>
              {availableAssets.length === 0 ? (
                <p className="muted">Belum ada aset gambar/cover reusable di Pustaka Aset.</p>
              ) : (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  <select value={linkAssetId} onChange={(e) => setLinkAssetId(e.target.value)} disabled={!canEdit}>
                    {availableAssets.map((a) => (
                      <option key={a.asset_id} value={a.asset_id}>
                        [{a.category}] {a.filename} ({a.asset_id})
                      </option>
                    ))}
                  </select>
                  <input
                    value={linkRole}
                    onChange={(e) => setLinkRole(e.target.value)}
                    placeholder="Peran aset (mis: visual_reference)"
                    style={{ maxWidth: 220 }}
                    disabled={!canEdit}
                  />
                  <button
                    className="btn"
                    disabled={!canEdit || busy || !linkAssetId}
                    onClick={() =>
                      runAction('Tautkan Aset ke Proyek', () =>
                        api.post(`/content/${detail.item.content_id}/assets/link`, {
                          asset_id: linkAssetId,
                          role: linkRole || 'visual_reference',
                        })
                      )
                    }
                  >
                    Tautkan Aset ke Scene
                  </button>
                </div>
              )}
              {(detail.project_assets || []).length > 0 && (
                <div className="btn-row" style={{ marginTop: 8 }}>
                  {detail.project_assets.map((pa) => (
                    <span key={pa.link_id} className={`badge ${pa.is_missing ? 'badge-fail' : 'badge-pass'}`}>
                      {pa.filename} ({pa.role})
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* 2. Voiceover Audio & Subtitles */}
          <div className="card">
            <h3>2. Voiceover (Google AI Studio Manual MP3/WAV) &amp; Subtitle Alignment</h3>
            <div className="field">
              <label>Unggah File MP3/WAV Voiceover</label>
              <input type="file" accept=".mp3,.wav,.m4a,.ogg" onChange={handleAudioUpload} disabled={!canEdit || busy} />
            </div>

            {!detail.latest_audio ? (
              <div className="empty-state">
                Belum ada file voiceover MP3/WAV. Buat voiceover secara manual di Google AI Studio lalu unggah di sini.
              </div>
            ) : (
              <div className="list-item">
                <div>
                  <strong>{detail.latest_audio.filename}</strong> — {detail.latest_audio.duration_seconds.toFixed(2)}s
                  ({detail.latest_audio.sample_rate} Hz, {detail.latest_audio.codec})
                </div>
                <div className="muted" style={{ marginTop: 4 }}>
                  Konsistensi Naskah: <strong>{detail.latest_audio.script_consistency_status}</strong> — {detail.latest_audio.script_consistency_notes}
                </div>
                <audio controls style={{ width: '100%', marginTop: 10 }} src={`/api/v1/assets/${detail.latest_audio.asset_id}/file`} />
                {peaks.length > 0 && (
                  <div style={{ display: 'flex', alignItems: 'flex-end', gap: 2, height: 42, marginTop: 10 }}>
                    {peaks.map((p, i) => (
                      <div
                        key={i}
                        style={{
                          flex: 1,
                          height: `${Math.max(8, Math.round(p * 100))}%`,
                          background: 'var(--amber)',
                          borderRadius: 2,
                        }}
                      />
                    ))}
                  </div>
                )}
                <div className="btn-row">
                  <button
                    className="btn"
                    disabled={!canEdit || busy}
                    onClick={() => runAction('Normalisasi Audio -16 LUFS', () => api.post(`/content/${detail.item.content_id}/audio/normalize`, {}))}
                  >
                    Normalisasi Audio (FFmpeg)
                  </button>
                  <button
                    className="btn btn-teal"
                    disabled={!canEdit || busy}
                    onClick={() => runAction('Alignment Subtitle ke Audio Aktual', () => api.post(`/content/${detail.item.content_id}/subtitles/align`, {}))}
                  >
                    Sinkronisasi Subtitle dari Audio Aktual
                  </button>
                  {detail.latest_subtitle && detail.latest_subtitle.alignment_status !== 'HUMAN_VERIFIED' && (
                    <button
                      className="btn"
                      disabled={!canEdit || busy}
                      onClick={() => {
                        const segs = JSON.parse(detail.latest_subtitle?.segments_json || '[]');
                        return runAction('Verifikasi Manual Subtitle', () =>
                          api.post(`/content/${detail.item.content_id}/subtitles/align`, {
                            custom_segments: segs,
                            verify_human: true,
                          })
                        );
                      }}
                    >
                      Tandai Subtitle Terverifikasi Manusia
                    </button>
                  )}
                </div>
              </div>
            )}

            {detail.latest_subtitle && (
              <div className="list-item">
                <div>Status Alignment: <span className="badge badge-pass">{detail.latest_subtitle.alignment_status}</span></div>
                <pre className="mono" style={{ whiteSpace: 'pre-wrap', maxHeight: 150, overflow: 'auto', marginTop: 8 }}>
                  {detail.latest_subtitle.srt_text}
                </pre>
              </div>
            )}

            <div className="list-item" style={{ marginTop: 10 }}>
              <h4>Audio Mixing (Voiceover + Musik Latar Opsional)</h4>
              <div className="grid-2">
                <div className="field">
                  <label>Musik Latar (dari Pustaka Aset Audio)</label>
                  <select value={bgMusicAssetId} onChange={(e) => setBgMusicAssetId(e.target.value)} disabled={!canEdit}>
                    <option value="">Tanpa Musik Latar (Voiceover Saja)</option>
                    {audioAssets
                      .filter((a) => a.asset_id !== detail.latest_audio?.asset_id)
                      .map((a) => (
                        <option key={a.asset_id} value={a.asset_id}>
                          {a.filename} ({a.asset_id})
                        </option>
                      ))}
                  </select>
                </div>
                <div style={{ display: 'flex', gap: 8 }}>
                  <div className="field" style={{ flex: 1 }}>
                    <label>Voice Gain</label>
                    <input type="number" step="0.05" min="0" max="2" value={voiceGain} onChange={(e) => setVoiceGain(e.target.value)} disabled={!canEdit} />
                  </div>
                  <div className="field" style={{ flex: 1 }}>
                    <label>Music Gain</label>
                    <input type="number" step="0.02" min="0" max="1" value={bgMusicGain} onChange={(e) => setBgMusicGain(e.target.value)} disabled={!canEdit} />
                  </div>
                </div>
              </div>
              <button
                className="btn"
                disabled={!canEdit || busy || !detail.latest_scene_plan}
                onClick={() =>
                  runAction('Simpan Pengaturan Audio Mixing', () =>
                    api.put(`/content/${detail.item.content_id}/audio/mix`, {
                      voice_gain: Number(voiceGain || 1.0),
                      bg_music_gain: Number(bgMusicGain || 0.14),
                      bg_music_asset_id: bgMusicAssetId,
                    })
                  )
                }
              >
                Simpan Audio Mix ke Scene Plan
              </button>
            </div>
          </div>

          {/* 3. Remotion Render, Metadata, QC */}
          <div className="card">
            <h3>3. Cloud Render Remotion 2D, Metadata 4 Platform &amp; QC Gate</h3>
            <div className="field" style={{ maxWidth: 340 }}>
              <label>Target Worker Eksekusi</label>
              <select value={workerMode} onChange={(e) => setWorkerMode(e.target.value)} disabled={!canEdit}>
                <option value="cloud_worker">Cloud Worker (Remote Polling / VPS Gratis)</option>
                <option value="github_actions">GitHub Actions Runner (Rp0 Dispatch/Poll)</option>
                <option value="local">Local Worker / Host Ini</option>
              </select>
            </div>
            <div className="btn-row">
              <button
                className="btn btn-primary"
                disabled={!canEdit || busy || !detail.latest_scene_plan}
                onClick={() =>
                  runAction('Antrekan Render ke Cloud/Worker', () =>
                    api.post(
                      `/content/${detail.item.content_id}/render?execute_immediately=false&worker_mode=${encodeURIComponent(workerMode)}&trigger_cloud=${workerMode === 'github_actions'}`,
                      {}
                    )
                  )
                }
              >
                Antrekan ke Cloud Worker
              </button>
              <button
                className="btn"
                disabled={!canEdit || busy || !detail.latest_scene_plan}
                onClick={() =>
                  runAction('Render MP4 Lokal Sekarang', () =>
                    api.post(`/content/${detail.item.content_id}/render?execute_immediately=true&worker_mode=local`, {})
                  )
                }
              >
                Render Lokal Sekarang
              </button>
              <button className="btn" onClick={() => onNavigate('renders')}>
                Buka Render Center
              </button>
              <button
                className="btn btn-teal"
                disabled={!canEdit || busy}
                onClick={() =>
                  runAction('Generate Metadata & Cover PNG', () =>
                    api.post(`/content/${detail.item.content_id}/metadata/generate`, {})
                  )
                }
              >
                Generate Metadata &amp; Cover PNG
              </button>
              <button
                className="btn"
                disabled={!canEdit || busy}
                onClick={() => runAction('Quality Control Gate', () => api.post(`/content/${detail.item.content_id}/qc/run`, {}))}
              >
                Jalankan QC Gate
              </button>
            </div>

            {detail.latest_render && (
              <div className="list-item" style={{ marginTop: 12 }}>
                <div>
                  Render #{detail.latest_render.id} ({detail.latest_render.composition}):{' '}
                  <span className={`badge ${detail.latest_render.status === 'SUCCEEDED' ? 'badge-pass' : detail.latest_render.status === 'FAILED' || detail.latest_render.status === 'CANCELLED' ? 'badge-fail' : 'badge-warn'}`}>
                    {detail.latest_render.status} ({detail.latest_render.progress_pct}%)
                  </span>
                </div>
                <div className="progress-track">
                  <div className="progress-fill" style={{ width: `${detail.latest_render.progress_pct}%` }} />
                </div>
                {detail.latest_render.error_message && <p className="alert alert-error" style={{ marginTop: 8 }}>{detail.latest_render.error_message}</p>}
                {detail.latest_render.status === 'SUCCEEDED' && detail.latest_render.output_asset_id && (
                  <div style={{ marginTop: 10 }}>
                    <video
                      controls
                      style={{ width: '100%', maxHeight: 360, borderRadius: 10 }}
                      src={`/api/v1/assets/${detail.latest_render.output_asset_id}/file`}
                    />
                    <div className="btn-row">
                      <a
                        className="btn btn-primary"
                        href={`/api/v1/assets/${detail.latest_render.output_asset_id}/file?download=true`}
                        download
                      >
                        Unduh MP4 ke HP
                      </a>
                    </div>
                  </div>
                )}
                <div className="btn-row">
                  {canEdit && (detail.latest_render.status === 'QUEUED' || detail.latest_render.status === 'RUNNING' || detail.latest_render.status === 'PAUSED_QUOTA') && (
                    <button
                      className="btn btn-danger"
                      disabled={busy}
                      onClick={() => runAction('Batalkan Render', () => api.post(`/renders/${detail.latest_render!.id}/cancel`, {}))}
                    >
                      Cancel Render
                    </button>
                  )}
                  {canEdit && (detail.latest_render.status === 'FAILED' || detail.latest_render.status === 'CANCELLED' || detail.latest_render.status === 'PAUSED_QUOTA') && (
                    <button
                      className="btn btn-teal"
                      disabled={busy}
                      onClick={() => runAction('Retry Render', () => api.post(`/renders/${detail.latest_render!.id}/retry`, {}))}
                    >
                      Retry Render
                    </button>
                  )}
                </div>
              </div>
            )}

            {detail.latest_qc && (
              <div className="list-item" style={{ marginTop: 12 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <strong>Hasil QC: {detail.latest_qc.overall_status}</strong>
                  {canEdit && detail.latest_qc.overall_status === 'WARNING' && (
                    <button
                      className="btn btn-primary"
                      onClick={() => runAction('Konfirmasi Warning QC', () => api.post(`/content/${detail.item.content_id}/qc/acknowledge`, {}))}
                    >
                      Konfirmasi Warning
                    </button>
                  )}
                </div>
                {detail.latest_qc.checks.map((c, idx) => (
                  <div key={idx} className="muted" style={{ marginTop: 6 }}>
                    <span className={`badge ${c.status === 'PASS' ? 'badge-pass' : c.status === 'FAIL' ? 'badge-fail' : 'badge-warn'}`}>
                      {c.status}
                    </span>{' '}
                    <strong>[{c.category}] {c.name}:</strong> {c.detail}
                  </div>
                ))}
              </div>
            )}

            {detail.platform_metadata.length > 0 && (
              <div className="list-item" style={{ marginTop: 12 }}>
                <h4>Edit Metadata Platform (Sebelum Approval)</h4>
                <div className="field">
                  <label>Platform</label>
                  <select
                    value={editPlatform}
                    onChange={(e) => {
                      setEditPlatform(e.target.value);
                      syncMetaDraft(detail, e.target.value);
                    }}
                  >
                    <option value="youtube">YouTube</option>
                    <option value="instagram">Instagram</option>
                    <option value="facebook">Facebook</option>
                    <option value="tiktok">TikTok</option>
                  </select>
                </div>
                <div className="field">
                  <label>Judul ({metaTitle.length}{editPlatform === 'youtube' ? '/100' : ''} karakter)</label>
                  <input value={metaTitle} onChange={(e) => setMetaTitle(e.target.value)} disabled={!canEdit} />
                </div>
                <div className="field">
                  <label>
                    Deskripsi / Caption ({metaBody.length}
                    {editPlatform === 'instagram' || editPlatform === 'tiktok' ? '/2200' : '/5000'} karakter)
                  </label>
                  <textarea rows={3} value={metaBody} onChange={(e) => setMetaBody(e.target.value)} disabled={!canEdit} />
                </div>
                <div className="field">
                  <label>Hashtags (pisahkan spasi)</label>
                  <input value={metaHashtags} onChange={(e) => setMetaHashtags(e.target.value)} disabled={!canEdit} />
                </div>
                <div className="field">
                  <label>Draft Pinned Comment</label>
                  <textarea rows={2} value={metaPinned} onChange={(e) => setMetaPinned(e.target.value)} disabled={!canEdit} />
                </div>
                <button
                  className="btn btn-primary"
                  disabled={!canEdit || busy}
                  onClick={() => {
                    if (!metaTitle.trim() || !metaBody.trim()) {
                      onError('Judul dan deskripsi/caption platform tidak boleh kosong.');
                      return;
                    }
                    if (editPlatform === 'youtube' && metaTitle.length > 100) {
                      onError('Judul YouTube melebihi batas 100 karakter.');
                      return;
                    }
                    if ((editPlatform === 'instagram' || editPlatform === 'tiktok') && metaBody.length > 2200) {
                      onError(`Caption ${editPlatform} melebihi batas 2200 karakter.`);
                      return;
                    }
                    const cur = detail.platform_metadata.find((m) => m.platform === editPlatform);
                    const parsedTags = metaHashtags
                      .split(/\s+/)
                      .map((s) => s.trim())
                      .filter(Boolean);
                    runAction(`Simpan Metadata ${editPlatform}`, () =>
                      api.put(`/content/${detail.item.content_id}/metadata/${editPlatform}`, {
                        title: metaTitle,
                        description_or_caption: metaBody,
                        tags: cur?.tags || [],
                        hashtags: parsedTags,
                        pinned_comment_draft: metaPinned,
                        story_poll: cur?.story_poll || {},
                        cover_asset_id: cur?.cover_asset_id || null,
                      })
                    );
                  }}
                >
                  Simpan Edit Metadata {editPlatform.toUpperCase()}
                </button>
              </div>
            )}
          </div>

          {/* 4. Long -> Shorts Extractor */}
          {detail.item.format === 'long' && (
            <div className="card">
              <h3>4. Ekstraktor Shorts dari Video Long (3–5 Kandidat)</h3>
              <button
                className="btn btn-teal"
                disabled={!canEdit || busy}
                onClick={() =>
                  runAction('Ekstrak 4 Kandidat Shorts', () =>
                    api.post(`/content/${detail.item.content_id}/shorts/extract`, { count: 4 })
                  )
                }
              >
                Ekstrak Kandidat Shorts
              </button>
              <div style={{ marginTop: 12 }}>
                {detail.short_candidates.length === 0 ? (
                  <div className="empty-state">Belum ada kandidat Shorts yang diekstrak dari Long ini.</div>
                ) : (
                  detail.short_candidates.map((cand) => (
                    <div key={cand.id} className="list-item">
                      <div>
                        <strong>{cand.candidate_code}:</strong> {cand.hook}{' '}
                        <span className={`badge ${cand.timestamps_verified ? 'badge-pass' : 'badge-warn'}`}>
                          {cand.timestamps_verified
                            ? `${cand.source_start_seconds}s – ${cand.source_end_seconds}s`
                            : 'Timestamp belum diverifikasi'}
                        </span>
                      </div>
                      <div className="muted" style={{ marginTop: 4 }}>{cand.core_point}</div>
                      <div className="btn-row">
                        {cand.child_short_content_id ? (
                          <button className="btn" onClick={() => onSelectId(cand.child_short_content_id!)}>
                            Buka Short: {cand.child_short_content_id}
                          </button>
                        ) : (
                          <button
                            className="btn btn-primary"
                            disabled={!canEdit || busy}
                            onClick={() => runAction('Promosikan ke Proyek Short', () => api.post(`/short-candidates/${cand.id}/promote`, {}))}
                          >
                            Jadikan Proyek Short
                          </button>
                        )}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
};

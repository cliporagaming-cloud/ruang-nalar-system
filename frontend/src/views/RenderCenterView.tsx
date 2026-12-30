import React, { useEffect, useState } from 'react';
import { api } from '../api/client';

interface RenderCenterViewProps {
  canEdit: boolean;
  isAdmin: boolean;
  onRefresh: () => Promise<void>;
  onError: (msg: string) => void;
}

export const RenderCenterView: React.FC<RenderCenterViewProps> = ({
  canEdit,
  isAdmin,
  onRefresh,
  onError,
}) => {
  const [renders, setRenders] = useState<any[]>([]);
  const [workers, setWorkers] = useState<any[]>([]);
  const [quota, setQuota] = useState<any>(null);
  const [cloud, setCloud] = useState<any>(null);
  const [filterFmt, setFilterFmt] = useState<'all' | 'RNLong' | 'RNShort'>('all');
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      const [r, w, q, c] = await Promise.all([
        api.get<any[]>('/renders'),
        api.get<any[]>('/worker/list'),
        api.get<any>('/quota/status'),
        api.get<any>('/cloud/providers'),
      ]);
      setRenders(r);
      setWorkers(w);
      setQuota(q);
      setCloud(c);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    const hasActive = renders.some((j) => j.status === 'QUEUED' || j.status === 'RUNNING');
    if (!hasActive) return;
    const timer = setInterval(() => {
      load();
    }, 4000);
    return () => clearInterval(timer);
  }, [renders]);

  const act = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(true);
    setMsg('');
    try {
      await fn();
      await load();
      await onRefresh();
      setMsg(`${label} berhasil.`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const filtered = renders.filter((r) => (filterFmt === 'all' ? true : r.composition === filterFmt));
  const limits = quota?.limits;
  const usage = quota?.usage;

  const gaugeClass = (pct: number) => (pct >= 100 ? 'gauge-full' : pct >= (limits?.quota_warn_pct || 80) ? 'gauge-warn' : '');

  return (
    <div>
      {msg && <div className="alert alert-success">{msg}</div>}

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <h2>Cloud Render Center &amp; Pemantauan Kuota (Rp0)</h2>
          <button className="btn" onClick={load} disabled={loading || busy}>
            {loading ? 'Memuat...' : 'Segarkan'}
          </button>
        </div>

        {quota?.quota_paused && (
          <div className="alert alert-error">
            <strong>Antrean Dijeda Otomatis:</strong> {quota.pause_reason} — Tidak ada tagihan atau auto-upgrade berbayar.
          </div>
        )}

        {(quota?.warnings || []).map((w: string, i: number) => (
          <div key={i} className="alert">{w}</div>
        ))}

        {quota && (
          <>
            <div className="stat-grid">
              <div className="stat-box">
                <div className="stat-val">
                  {usage.monthly_render_minutes_used}/{limits.monthly_render_minutes_limit}m
                </div>
                <div className="stat-lbl">Menit Render Bulan Ini ({usage.monthly_render_pct}%)</div>
                <div className="progress-track">
                  <div className={`progress-fill ${gaugeClass(usage.monthly_render_pct)}`} style={{ width: `${usage.monthly_render_pct}%` }} />
                </div>
              </div>
              <div className="stat-box">
                <div className="stat-val">
                  {usage.storage_used_mb}/{limits.storage_quota_mb} MB
                </div>
                <div className="stat-lbl">Penyimpanan Terpakai ({usage.storage_used_pct}%)</div>
                <div className="progress-track">
                  <div className={`progress-fill ${gaugeClass(usage.storage_used_pct)}`} style={{ width: `${usage.storage_used_pct}%` }} />
                </div>
              </div>
              <div className="stat-box">
                <div className="stat-val">
                  {usage.active_concurrent_renders}/{limits.max_concurrent_renders}
                </div>
                <div className="stat-lbl">Concurrent Render Aktif</div>
              </div>
              <div className="stat-box">
                <div className="stat-val">
                  {usage.daily_publish_jobs}/{limits.daily_publish_limit}
                </div>
                <div className="stat-lbl">Publish Job Hari Ini</div>
              </div>
            </div>

            <div className="btn-row">
              <span className="badge badge-pass">Billing: {quota.billing_status}</span>
              <span className="badge">Maks Upload: {limits.max_upload_mb} MB</span>
              <span className="badge">Compute: {cloud?.active?.compute_provider || 'local'}</span>
              <span className="badge">Storage: {cloud?.active?.storage?.provider || 'local'}</span>
              <span className="badge">DB: {cloud?.active?.database?.active_driver || 'sqlite3'}</span>
              {isAdmin && !quota.quota_paused && (
                <button
                  className="btn btn-danger"
                  disabled={busy}
                  onClick={() => act('Jeda Kuota Sistem', () => api.post('/quota/pause', { reason: 'Dijeda manual dari Render Center' }))}
                >
                  Pause Antrean Kuota
                </button>
              )}
              {isAdmin && quota.quota_paused && (
                <button
                  className="btn btn-primary"
                  disabled={busy}
                  onClick={() => act('Lanjutkan Kuota Sistem', () => api.post('/quota/resume', {}))}
                >
                  Resume Antrean Render
                </button>
              )}
            </div>
          </>
        )}
      </div>

      <div className="card">
        <h3>Cloud Worker Terdaftar ({workers.length})</h3>
        {workers.length === 0 ? (
          <div className="empty-state">
            Belum ada cloud worker aktif yang melapor. Jalankan <code>python -m backend.app.worker</code> di host atau GitHub Actions workflow.
          </div>
        ) : (
          <div className="grid-2">
            {workers.map((w) => (
              <div key={w.worker_id} className="list-item">
                <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 }}>
                  <strong>{w.display_name || w.worker_id}</strong>
                  <span className={`badge ${w.status === 'ONLINE' || w.status === 'BUSY' ? 'badge-pass' : 'badge-warn'}`}>
                    {w.status}
                  </span>
                </div>
                <div className="muted mono" style={{ marginTop: 4 }}>
                  Provider: {w.provider} • Max Concurrent: {w.max_concurrent} • Heartbeat: {w.last_heartbeat_at}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
          <h3 style={{ marginBottom: 0 }}>Antrean &amp; Hasil Render ({filtered.length})</h3>
          <div className="segmented">
            <button className={`seg-btn ${filterFmt === 'all' ? 'active' : ''}`} onClick={() => setFilterFmt('all')}>
              Semua
            </button>
            <button className={`seg-btn ${filterFmt === 'RNLong' ? 'active' : ''}`} onClick={() => setFilterFmt('RNLong')}>
              Long 16:9
            </button>
            <button className={`seg-btn ${filterFmt === 'RNShort' ? 'active' : ''}`} onClick={() => setFilterFmt('RNShort')}>
              Shorts 9:16
            </button>
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="empty-state">Belum ada job render. Antrekan render dari tab Produksi.</div>
        ) : (
          filtered.map((j) => (
            <div key={j.id} className="list-item">
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                <div>
                  <strong>#{j.id} • {j.content_id}</strong> ({j.composition})
                  {j.content_title && <div className="muted">{j.content_title}</div>}
                </div>
                <span
                  className={`badge ${
                    j.status === 'SUCCEEDED'
                      ? 'badge-pass'
                      : j.status === 'FAILED' || j.status === 'CANCELLED'
                      ? 'badge-fail'
                      : 'badge-warn'
                  }`}
                >
                  {j.status} ({j.progress_pct}%)
                </span>
              </div>

              <div className="progress-track">
                <div className="progress-fill" style={{ width: `${j.progress_pct}%` }} />
              </div>

              <div className="mono muted" style={{ marginTop: 6 }}>
                Worker: {j.worker_mode || 'local'} ({j.worker_id || 'belum diklaim'}) • Percobaan: {j.attempts}/{j.max_attempts}
                {j.duration_rendered_seconds ? ` • Waktu Render: ${j.duration_rendered_seconds}s` : ''}
              </div>

              {j.error_message && <div className="alert alert-error" style={{ marginTop: 8 }}>{j.error_message}</div>}

              {j.status === 'SUCCEEDED' && j.output_asset_id && (
                <div style={{ marginTop: 10 }}>
                  <video
                    controls
                    style={{ width: '100%', maxHeight: 320, borderRadius: 10 }}
                    src={`/api/v1/assets/${j.output_asset_id}/file`}
                  />
                </div>
              )}

              <div className="btn-row">
                {canEdit && j.status === 'QUEUED' && (
                  <button
                    className="btn btn-primary"
                    disabled={busy}
                    onClick={() => act(`Eksekusi Render #${j.id}`, () => api.post(`/renders/${j.id}/run`, {}))}
                  >
                    Jalankan Lokal
                  </button>
                )}
                {canEdit && (j.status === 'QUEUED' || j.status === 'RUNNING' || j.status === 'PAUSED_QUOTA') && (
                  <button
                    className="btn btn-danger"
                    disabled={busy}
                    onClick={() => act(`Batalkan Render #${j.id}`, () => api.post(`/renders/${j.id}/cancel`, {}))}
                  >
                    Cancel Job
                  </button>
                )}
                {canEdit && (j.status === 'FAILED' || j.status === 'CANCELLED' || j.status === 'PAUSED_QUOTA') && j.attempts < j.max_attempts && (
                  <button
                    className="btn btn-teal"
                    disabled={busy}
                    onClick={() => act(`Retry Render #${j.id}`, () => api.post(`/renders/${j.id}/retry`, {}))}
                  >
                    Retry ({j.attempts}/{j.max_attempts})
                  </button>
                )}
                {j.status === 'SUCCEEDED' && j.output_asset_id && (
                  <a
                    className="btn btn-primary"
                    href={`/api/v1/assets/${j.output_asset_id}/file?download=true`}
                    download
                  >
                    Unduh MP4 ke HP
                  </a>
                )}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
};

import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { ContentItem } from '../types';

export const AnalyticsView: React.FC<{
  items: ContentItem[];
  canEdit: boolean;
  onError: (m: string) => void;
}> = ({ items, canEdit, onError }) => {
  const [overview, setOverview] = useState<any>(null);
  const [notifications, setNotifications] = useState<any[]>([]);
  const [cid, setCid] = useState(items[0]?.content_id || '');
  const [platform, setPlatform] = useState('youtube');
  const [origin, setOrigin] = useState<'REAL_OBSERVED' | 'SIMULATED_DRY_RUN' | 'IMPORTED_REPORT'>('REAL_OBSERVED');
  const [views, setViews] = useState('');
  const [watchTime, setWatchTime] = useState('');
  const [avd, setAvd] = useState('');
  const [retention, setRetention] = useState('');
  const [ctr, setCtr] = useState('');
  const [likes, setLikes] = useState('');
  const [comments, setComments] = useState('');
  const [shares, setShares] = useState('');
  const [followers, setFollowers] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);

  const load = async () => {
    try {
      const [a, n] = await Promise.all([api.get('/analytics'), api.get<any[]>('/notifications')]);
      setOverview(a);
      setNotifications(n);
    } catch (err: any) {
      onError(err.message);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    if (!cid && items.length > 0) setCid(items[0].content_id);
  }, [items.length]);

  const submitMetric = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cid) {
      onError('Pilih konten terlebih dahulu.');
      return;
    }
    const numOrNull = (val: string, floatMode = false) =>
      val.trim() === '' ? null : floatMode ? Number(val) : Math.round(Number(val));

    if (retention && (Number(retention) < 0 || Number(retention) > 100)) {
      onError('Retensi harus antara 0% dan 100%.');
      return;
    }
    if (ctr && (Number(ctr) < 0 || Number(ctr) > 100)) {
      onError('CTR harus antara 0% dan 100%.');
      return;
    }

    setBusy(true);
    setMsg('');
    try {
      await api.post(`/analytics/${cid}`, {
        platform,
        views: numOrNull(views),
        watch_time_seconds: numOrNull(watchTime),
        avg_view_duration_seconds: numOrNull(avd, true),
        retention_pct: numOrNull(retention, true),
        ctr_pct: numOrNull(ctr, true),
        likes: numOrNull(likes),
        comments: numOrNull(comments),
        shares: numOrNull(shares),
        followers_gained: numOrNull(followers),
        data_origin: origin,
        metric_source: origin === 'SIMULATED_DRY_RUN' ? 'dry_run_simulation' : 'owner_studio_report',
      });
      setViews('');
      setWatchTime('');
      setAvd('');
      setRetention('');
      setCtr('');
      setLikes('');
      setComments('');
      setShares('');
      setFollowers('');
      await load();
      setMsg(`Snapshot ${origin} tersimpan untuk ${cid} (${platform}).`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const realSummary = overview?.summary?.real_observed;
  const simSummary = overview?.summary?.simulated_dry_run;
  const unavailable: string[] = overview?.summary?.unavailable_metrics || [];

  return (
    <div>
      {msg && <div className="alert alert-success">{msg}</div>}

      {!overview ? (
        <div className="alert">Memuat analitik &amp; laporan sistem...</div>
      ) : (
        <>
          <div className="card">
            <h2>Analitik Terukur — Pemisahan Data Asli vs Simulasi vs Belum Tersedia</h2>
            <div className="stat-grid">
              <div className="stat-box"><div className="stat-val">{overview.throughput.total_content_items}</div><div className="stat-lbl">Total Konten</div></div>
              <div className="stat-box"><div className="stat-val">{realSummary?.views ?? 'N/A'}</div><div className="stat-lbl">Views Asli</div></div>
              <div className="stat-box"><div className="stat-val">{realSummary?.watch_time_seconds != null ? `${realSummary.watch_time_seconds}s` : 'N/A'}</div><div className="stat-lbl">Watch Time Asli</div></div>
              <div className="stat-box"><div className="stat-val">{realSummary?.engagement_rate_pct != null ? `${realSummary.engagement_rate_pct}%` : 'N/A'}</div><div className="stat-lbl">Engagement Asli</div></div>
              <div className="stat-box"><div className="stat-val">{realSummary?.avg_retention_pct != null ? `${realSummary.avg_retention_pct}%` : 'N/A'}</div><div className="stat-lbl">Rata-rata Retensi</div></div>
              <div className="stat-box"><div className="stat-val">{realSummary?.avg_ctr_pct != null ? `${realSummary.avg_ctr_pct}%` : 'N/A'}</div><div className="stat-lbl">CTR Asli</div></div>
              <div className="stat-box"><div className="stat-val">{realSummary?.followers_gained ?? 'N/A'}</div><div className="stat-lbl">Growth Follower</div></div>
              <div className="stat-box"><div className="stat-val">{overview.publishing.live_success_rate_pct ?? '-'}%</div><div className="stat-lbl">Rasio Sukses Live</div></div>
            </div>

            <div className="list-item">
              <div>
                <strong>Data Simulasi / DRY-RUN terpisah:</strong> {simSummary?.snapshots_count || 0} snapshot
                {simSummary?.views != null ? ` (${simSummary.views} views simulasi — tidak digabung ke metrik asli)` : ''}
              </div>
              <div className="muted" style={{ marginTop: 4 }}>
                <strong>Metrik Belum Tersedia dari Sumber Asli:</strong>{' '}
                {unavailable.length ? unavailable.join(', ') : 'Seluruh metrik utama tersedia.'}
              </div>
            </div>

            <h4>Rekomendasi Berbasis Data Teramati</h4>
            {overview.recommendations.map((r: string, i: number) => (
              <div key={i} className="list-item">{r}</div>
            ))}
          </div>

          <div className="card">
            <h3>Perbandingan Platform (Data Asli Terobservasi)</h3>
            <div className="table-scroll">
              <table className="rn-table">
                <thead>
                  <tr>
                    <th>Platform</th>
                    <th>Views</th>
                    <th>Watch Time</th>
                    <th>Retensi</th>
                    <th>CTR</th>
                    <th>Engagement</th>
                    <th>Follower +</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(overview.platform_comparison || {}).map(([plat, grp]: any) => {
                    const r = grp.real_observed || {};
                    return (
                      <tr key={plat}>
                        <td><strong>{plat.toUpperCase()}</strong></td>
                        <td>{r.views ?? 'Belum tersedia'}</td>
                        <td>{r.watch_time_seconds != null ? `${r.watch_time_seconds}s` : 'Belum tersedia'}</td>
                        <td>{r.avg_retention_pct != null ? `${r.avg_retention_pct}%` : 'Belum tersedia'}</td>
                        <td>{r.avg_ctr_pct != null ? `${r.avg_ctr_pct}%` : 'Belum tersedia'}</td>
                        <td>{r.engagement_rate_pct != null ? `${r.engagement_rate_pct}%` : 'Belum tersedia'}</td>
                        <td>{r.followers_gained ?? 'Belum tersedia'}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <h3>Laporan Harian (14 Hari • WIB)</h3>
              {overview.daily_report?.length === 0 ? (
                <div className="empty-state">Belum ada aktivitas harian.</div>
              ) : (
                <div className="table-scroll">
                  <table className="rn-table">
                    <thead><tr><th>Tanggal</th><th>Diproduksi</th><th>Views</th><th>Retensi</th></tr></thead>
                    <tbody>
                      {overview.daily_report.map((d: any) => (
                        <tr key={d.date_wib}>
                          <td>{d.date_wib}</td>
                          <td>{d.produced_items}</td>
                          <td>{d.views ?? '-'}</td>
                          <td>{d.avg_retention_pct != null ? `${d.avg_retention_pct}%` : '-'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="card">
              <h3>Laporan Mingguan (ISO Week)</h3>
              {overview.weekly_report?.length === 0 ? (
                <div className="empty-state">Belum ada data mingguan.</div>
              ) : (
                <div className="table-scroll">
                  <table className="rn-table">
                    <thead><tr><th>Minggu</th><th>Diproduksi</th><th>Views</th><th>Engagement</th></tr></thead>
                    <tbody>
                      {overview.weekly_report.map((w: any) => (
                        <tr key={w.week_iso}>
                          <td>{w.week_iso}</td>
                          <td>{w.produced_items}</td>
                          <td>{w.views ?? '-'}</td>
                          <td>{w.engagement_rate_pct != null ? `${w.engagement_rate_pct}%` : '-'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </>
      )}

      <div className="card">
        <h3>Catat Snapshot Metrik (Asli / Simulasi Terlabeli)</h3>
        {items.length === 0 ? (
          <div className="empty-state">Buat minimal 1 konten terlebih dahulu untuk mencatat metrik.</div>
        ) : (
          <form onSubmit={submitMetric} className="grid-2">
            <div className="field">
              <label>Konten</label>
              <select value={cid} onChange={(e) => setCid(e.target.value)} disabled={!canEdit}>
                {items.map((it) => (
                  <option key={it.content_id} value={it.content_id}>{it.content_id} — {it.title}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Platform &amp; Asal Data</label>
              <div style={{ display: 'flex', gap: 8 }}>
                <select value={platform} onChange={(e) => setPlatform(e.target.value)} disabled={!canEdit}>
                  <option value="youtube">YouTube</option>
                  <option value="instagram">Instagram</option>
                  <option value="facebook">Facebook</option>
                  <option value="tiktok">TikTok</option>
                </select>
                <select value={origin} onChange={(e) => setOrigin(e.target.value as any)} disabled={!canEdit}>
                  <option value="REAL_OBSERVED">Data Asli (REAL_OBSERVED)</option>
                  <option value="IMPORTED_REPORT">Laporan Impor</option>
                  <option value="SIMULATED_DRY_RUN">Simulasi Uji (SIMULATED)</option>
                </select>
              </div>
            </div>
            <div className="field"><label>Views</label><input type="number" min="0" value={views} onChange={(e) => setViews(e.target.value)} disabled={!canEdit} /></div>
            <div className="field"><label>Watch Time (detik)</label><input type="number" min="0" value={watchTime} onChange={(e) => setWatchTime(e.target.value)} disabled={!canEdit} /></div>
            <div className="field"><label>Avg View Duration (detik)</label><input type="number" step="0.1" min="0" value={avd} onChange={(e) => setAvd(e.target.value)} disabled={!canEdit} /></div>
            <div className="field"><label>Retensi (%)</label><input type="number" step="0.1" min="0" max="100" value={retention} onChange={(e) => setRetention(e.target.value)} disabled={!canEdit} /></div>
            <div className="field"><label>CTR (% • bila tersedia)</label><input type="number" step="0.1" min="0" max="100" value={ctr} onChange={(e) => setCtr(e.target.value)} disabled={!canEdit} /></div>
            <div className="field"><label>Pertumbuhan Subscriber/Follower</label><input type="number" value={followers} onChange={(e) => setFollowers(e.target.value)} disabled={!canEdit} /></div>
            <div className="field"><label>Likes</label><input type="number" min="0" value={likes} onChange={(e) => setLikes(e.target.value)} disabled={!canEdit} /></div>
            <div className="field"><label>Comments</label><input type="number" min="0" value={comments} onChange={(e) => setComments(e.target.value)} disabled={!canEdit} /></div>
            <div className="field"><label>Shares</label><input type="number" min="0" value={shares} onChange={(e) => setShares(e.target.value)} disabled={!canEdit} /></div>
            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <button className="btn btn-primary" type="submit" disabled={!canEdit || busy}>Simpan Snapshot Metrik</button>
            </div>
          </form>
        )}
      </div>

      <div className="card">
        <h3>Notifikasi Internal Sistem ({notifications.length})</h3>
        {notifications.length === 0 ? (
          <div className="empty-state">Belum ada log notifikasi.</div>
        ) : (
          notifications.map((n) => (
            <div key={n.id} className="list-item">
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                <strong>[{n.event_type}] {n.title}</strong>
                <span className="badge">{n.delivery_status}</span>
              </div>
              <div className="muted">{n.message}</div>
            </div>
          ))
        )}
      </div>
    </div>
  );
};

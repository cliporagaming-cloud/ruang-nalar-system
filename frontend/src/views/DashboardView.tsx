import React from 'react';
import type { ContentItem } from '../types';

interface DashboardViewProps {
  health: any;
  items: ContentItem[];
  slots: any[];
  queue: any[];
  manualTasks: any[];
  loading: boolean;
  onSelectContent: (contentId: string, targetTab: string) => void;
  onNavigate: (tab: string) => void;
}

export const DashboardView: React.FC<DashboardViewProps> = ({
  health,
  items,
  slots,
  queue,
  manualTasks,
  loading,
  onSelectContent,
  onNavigate,
}) => {
  const awaiting = items.filter((i) => i.state === 'AWAITING_APPROVAL' || i.state === 'PENDING_APPROVAL');
  const pendingTasks = manualTasks.filter((t) => t.status === 'PENDING');
  const quota = health?.quota;

  const stageCounts = items.reduce<Record<string, number>>((acc, it) => {
    acc[it.state] = (acc[it.state] || 0) + 1;
    return acc;
  }, {});

  return (
    <div>
      <div className="alert">
        <strong>RUANG NALAR V3.1 Mobile Cloud • Kebijakan Biaya Tambahan Rp0</strong> — Android sebagai pusat kendali; backend &amp; Remotion cloud worker bebas tagihan otomatis dan terkunci Approval.
      </div>

      {quota?.quota_paused && (
        <div className="alert alert-error">
          <strong>Kuota Gratis Dijeda Otomatis:</strong> {quota.pause_reason}
        </div>
      )}

      <div className="stat-grid">
        <div className="stat-box">
          <div className="stat-val">{loading && items.length === 0 ? '...' : items.length}</div>
          <div className="stat-lbl">Total Item Konten</div>
        </div>
        <div className="stat-box">
          <div className="stat-val">{awaiting.length}</div>
          <div className="stat-lbl">Menunggu Approval</div>
        </div>
        <div className="stat-box">
          <div className="stat-val">{health?.workers_online ?? 0}</div>
          <div className="stat-lbl">Cloud Worker Online</div>
        </div>
        <div className="stat-box">
          <div className="stat-val">{pendingTasks.length}</div>
          <div className="stat-lbl">Tugas Manual Pin/Poll</div>
        </div>
      </div>

      <div className="card">
        <h3>Aksi Cepat Mobile (Android Chrome)</h3>
        <div className="btn-row">
          <button className="btn btn-primary" onClick={() => onNavigate('director')}>+ Ide Content Director</button>
          <button className="btn btn-teal" onClick={() => onNavigate('studio')}>Long &amp; Shorts Studio</button>
          <button className="btn" onClick={() => onNavigate('renders')}>Render Center &amp; Kuota</button>
          <button className="btn" onClick={() => onNavigate('approval')}>Approval ({awaiting.length})</button>
        </div>
      </div>

      <div className="card">
        <h3>Distribusi Tahap Pipeline Aktual (Single DB Source of Truth)</h3>
        {items.length === 0 ? (
          <div className="empty-state">
            Belum ada konten di database. Mulai dari tab <strong>Director</strong> untuk membuat topik pertama.
          </div>
        ) : (
          <div className="btn-row">
            {Object.entries(stageCounts).map(([st, cnt]) => (
              <span key={st} className="badge">
                {st}: {cnt}
              </span>
            ))}
          </div>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <h3>Antrean Approval Cepat (Mobile)</h3>
          {awaiting.length === 0 ? (
            <div className="empty-state">Belum ada konten menunggu persetujuan manusia.</div>
          ) : (
            awaiting.map((it) => (
              <div key={it.content_id} className="list-item">
                <div><strong>{it.title}</strong></div>
                <div className="muted">{it.content_id} • {it.format.toUpperCase()} • QC: {it.qc_status}</div>
                <div className="btn-row">
                  <button
                    className="btn btn-primary"
                    onClick={() => onSelectContent(it.content_id, 'approval')}
                  >
                    Tinjau &amp; Approve
                  </button>
                </div>
              </div>
            ))
          )}
        </div>

        <div className="card">
          <h3>Slot Harian WIB ({health?.timezone || 'Asia/Jakarta'}) • Queue: {queue.length}</h3>
          {slots.length === 0 ? (
            <div className="empty-state">Memuat jadwal harian...</div>
          ) : (
            slots.map((s) => (
              <div key={s.id} className="list-item" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <strong>{s.time_wib} WIB</strong> — {s.slot_label}
                </div>
                <span className={`badge ${s.enabled ? 'badge-pass' : 'badge-warn'}`}>
                  {s.format.toUpperCase()} • {s.enabled ? 'AKTIF' : 'PAUSE'}
                </span>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="card">
        <h3>Status Infrastruktur Cloud, Worker &amp; Kuota (Rp0)</h3>
        {health ? (
          <>
            <div className="btn-row">
              <span className={`badge ${health.tools?.ffmpeg?.available ? 'badge-pass' : 'badge-fail'}`}>
                FFmpeg: {health.tools?.ffmpeg?.available ? 'Siap' : 'Tidak Ada'}
              </span>
              <span className={`badge ${health.tools?.remotion?.available ? 'badge-pass' : 'badge-fail'}`}>
                Remotion 2D: {health.tools?.remotion?.available ? 'Siap' : 'Belum Terpasang'}
              </span>
              <span className="badge">Compute: {health.compute_provider || 'local'}</span>
              <span className="badge">Storage: {health.storage_provider?.provider || 'local'}</span>
              <span className="badge">DB: {health.database?.active_driver || 'sqlite3'}</span>
              {quota && (
                <span className="badge badge-warn">
                  Kuota Render: {quota.usage.monthly_render_minutes_used}/{quota.limits.monthly_render_minutes_limit}m
                </span>
              )}
              <span className="badge badge-warn">
                Dry-Run: {health.publishing_dry_run ? 'ON (Aman)' : 'LIVE'}
              </span>
            </div>
            <p className="muted" style={{ marginTop: 10, marginBottom: 0 }}>
              Seluruh kontrol &amp; approval berjalan langsung di Chrome Android Anda; rendering video Remotion dijalankan oleh worker/cloud worker — bukan di browser HP.
            </p>
          </>
        ) : (
          <p className="muted">Memuat status kesehatan sistem...</p>
        )}
      </div>
    </div>
  );
};

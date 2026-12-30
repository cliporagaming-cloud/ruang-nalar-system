import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { ContentItem } from '../types';

interface SchedulePublishViewProps {
  items: ContentItem[];
  slots: any[];
  queue: any[];
  manualTasks: any[];
  isAdmin: boolean;
  onRefresh: () => Promise<void>;
  onError: (m: string) => void;
}

export const SchedulePublishView: React.FC<SchedulePublishViewProps> = ({
  items,
  slots,
  queue,
  manualTasks,
  isAdmin,
  onRefresh,
  onError,
}) => {
  const approved = items.filter((i) => i.state === 'APPROVED' || i.state === 'SCHEDULED');
  const [selectedId, setSelectedId] = useState(approved[0]?.content_id || items[0]?.content_id || '');
  const [dryRun, setDryRun] = useState(true);
  const [capabilities, setCapabilities] = useState<any[]>([]);
  const [slotTimes, setSlotTimes] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  useEffect(() => {
    api.get<any[]>('/publishing/capabilities').then(setCapabilities).catch(() => {});
  }, []);

  useEffect(() => {
    const nextMap: Record<number, string> = {};
    slots.forEach((s) => {
      nextMap[s.id] = s.time_wib;
    });
    setSlotTimes(nextMap);
  }, [slots]);

  const scheduleAll = async () => {
    if (!selectedId) {
      onError('Pilih konten terlebih dahulu.');
      return;
    }
    setBusy(true);
    setMsg('');
    try {
      await api.post(`/content/${selectedId}/publish/schedule`, {
        platforms: ['youtube', 'instagram', 'facebook', 'tiktok'],
        dry_run: dryRun,
      });
      await onRefresh();
      setMsg(`Jadwal publikasi (${dryRun ? 'DRY-RUN' : 'LIVE'}) dibuat untuk ${selectedId}.`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const act = async (path: string, label?: string) => {
    setBusy(true);
    setMsg('');
    try {
      await api.post(path, {});
      await onRefresh();
      if (label) setMsg(`${label} berhasil.`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const updateSlot = async (slot: any, toggleEnabled?: boolean) => {
    const timeVal = (slotTimes[slot.id] || slot.time_wib).trim();
    if (!/^\d{2}:\d{2}$/.test(timeVal)) {
      onError('Format jam WIB harus HH:MM, misal 06:00.');
      return;
    }
    setBusy(true);
    setMsg('');
    try {
      await api.put(`/scheduler/slots/${slot.id}`, {
        time_wib: timeVal,
        enabled: toggleEnabled ? !slot.enabled : slot.enabled,
      });
      await onRefresh();
      setMsg(`Slot ${slot.slot_label} diperbarui (${timeVal} WIB).`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {msg && <div className="alert alert-success">{msg}</div>}
      {!isAdmin && (
        <div className="alert">Aksi penjadwalan dan eksekusi publish dikunci ke role `owner`/`admin`.</div>
      )}

      <div className="card">
        <h2>Jadwalkan Publikasi (Asia/Jakarta • Terkunci Approval)</h2>
        {items.length === 0 ? (
          <div className="empty-state">Belum ada item konten yang siap dijadwalkan.</div>
        ) : (
          <>
            <div className="field">
              <label>Konten Target (Hanya yang sudah APPROVED lolos)</label>
              <select value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
                {items.map((it) => (
                  <option key={it.content_id} value={it.content_id}>
                    [{it.state}] {it.content_id} — {it.title}
                  </option>
                ))}
              </select>
            </div>
            <label style={{ display: 'flex', alignItems: 'center', gap: 10, minHeight: 44 }}>
              <input
                type="checkbox"
                checked={dryRun}
                onChange={(e) => setDryRun(e.target.checked)}
                style={{ width: 20, height: 20 }}
                disabled={!isAdmin}
              />
              <span>Mode DRY-RUN (Tidak mengirim permintaan publikasi eksternal)</span>
            </label>
            <button className="btn btn-primary" onClick={scheduleAll} disabled={!isAdmin || busy || !selectedId}>
              Jadwalkan ke 4 Platform
            </button>
          </>
        )}
      </div>

      <div className="card">
        <h3>Antrean Publikasi ({queue.length})</h3>
        {queue.length === 0 ? (
          <div className="empty-state">Belum ada job publikasi dalam antrean.</div>
        ) : (
          queue.map((j) => (
            <div key={j.id} className="list-item">
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                <strong>{j.content_id} • {j.platform.toUpperCase()}</strong>
                <span className={`badge ${j.status === 'DRY_RUN_OK' || j.status === 'PUBLISHED' ? 'badge-pass' : j.status === 'FAILED' || j.status === 'BLOCKED' ? 'badge-fail' : 'badge-warn'}`}>
                  {j.status} {j.dry_run ? '(DRY-RUN)' : '(LIVE)'}
                </span>
              </div>
              <div className="muted">Jadwal: {j.scheduled_at_jakarta} • Percobaan: {j.attempts}/{j.max_attempts}</div>
              {j.error_message && <div className="alert alert-error" style={{ marginTop: 8 }}>{j.error_message}</div>}
              {isAdmin && (
                <div className="btn-row">
                  {j.status === 'QUEUED' && <button className="btn btn-primary" disabled={busy} onClick={() => act(`/publishing/jobs/${j.id}/run`, `Job #${j.id} dijalankan`)}>Jalankan Sekarang</button>}
                  {j.status === 'QUEUED' && <button className="btn" disabled={busy} onClick={() => act(`/publishing/jobs/${j.id}/pause`, 'Job di-pause')}>Pause</button>}
                  {j.status === 'PAUSED' && <button className="btn btn-teal" disabled={busy} onClick={() => act(`/publishing/jobs/${j.id}/resume`, 'Job dilanjutkan')}>Resume</button>}
                  {(j.status === 'FAILED' || j.status === 'BLOCKED') && <button className="btn" disabled={busy} onClick={() => act(`/publishing/jobs/${j.id}/retry`, 'Retry dijadwalkan')}>Retry</button>}
                </div>
              )}
            </div>
          ))
        )}
      </div>

      <div className="card">
        <h3>Tugas Manual (Pin Komentar, Related Video, IG Story Poll)</h3>
        {manualTasks.length === 0 ? (
          <div className="empty-state">Belum ada tugas manual.</div>
        ) : (
          manualTasks.map((t) => (
            <div key={t.id} className="list-item">
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                <strong>[{t.platform.toUpperCase()}] {t.task_type} — {t.content_id}</strong>
                <span className={`badge ${t.status === 'DONE' ? 'badge-pass' : 'badge-warn'}`}>{t.status}</span>
              </div>
              <p className="muted">{t.instructions}</p>
              <pre className="mono" style={{ whiteSpace: 'pre-wrap', background: 'var(--navy)', padding: 10, borderRadius: 8 }}>{t.copy_text}</pre>
              <div className="btn-row">
                <button
                  className="btn"
                  onClick={() => {
                    navigator.clipboard?.writeText(t.copy_text);
                    setMsg('Teks tugas manual disalin ke clipboard.');
                  }}
                >
                  Salin Teks
                </button>
                {t.status === 'PENDING' && (
                  <button className="btn btn-primary" disabled={busy} onClick={() => act(`/manual-tasks/${t.id}/complete`, 'Tugas manual selesai')}>
                    Tandai Selesai
                  </button>
                )}
              </div>
            </div>
          ))
        )}
      </div>

      <div className="card">
        <h3>Matriks Kapabilitas &amp; Batasan API Platform</h3>
        {capabilities.length === 0 ? (
          <div className="empty-state">Memuat kapabilitas adapter...</div>
        ) : (
          <div className="grid-2">
            {capabilities.map((cap) => (
              <div key={cap.platform} className="list-item">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                  <strong>{cap.platform.toUpperCase()}</strong>
                  <span className={`badge ${cap.credentials_configured ? 'badge-pass' : 'badge-warn'}`}>
                    {cap.credentials_configured ? 'Creds Siap (Perlu Uji Live)' : 'Belum OAuth'}
                  </span>
                </div>
                <div className="muted"><strong>Terimplementasi:</strong> {(cap.implemented_in_system || []).join(', ')}</div>
                <div className="muted" style={{ marginTop: 4 }}><strong>Perlu OAuth:</strong> {(cap.requires_oauth_credentials || []).join(', ')}</div>
                <div className="muted" style={{ marginTop: 4 }}><strong>Batasan API:</strong> {(cap.platform_api_limitations || []).join('; ')}</div>
                <div className="muted" style={{ marginTop: 4 }}><strong>Manual-Only:</strong> {(cap.manual_only_tasks || []).join(', ')}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="card">
        <h3>Pengaturan Slot Jadwal Harian (WIB • Editable)</h3>
        {slots.map((s) => (
          <div key={s.id} className="list-item" style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
            <div>
              <strong>{s.slot_label}</strong> ({s.format})
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <input
                value={slotTimes[s.id] ?? s.time_wib}
                onChange={(e) => setSlotTimes({ ...slotTimes, [s.id]: e.target.value })}
                style={{ width: 92, minHeight: 38, padding: '6px 10px', background: 'var(--navy)', border: '1px solid var(--navy-border)', color: 'var(--ivory)', borderRadius: 8 }}
                disabled={!isAdmin}
              />
              {isAdmin && (
                <>
                  <button className="btn" onClick={() => updateSlot(s, false)} disabled={busy}>Simpan Jam</button>
                  <button className="btn" onClick={() => updateSlot(s, true)} disabled={busy}>
                    {s.enabled ? 'Nonaktifkan' : 'Aktifkan'}
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

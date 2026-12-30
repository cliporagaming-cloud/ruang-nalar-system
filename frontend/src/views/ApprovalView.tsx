import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import type { ContentDetail, ContentItem } from '../types';

interface ApprovalViewProps {
  items: ContentItem[];
  selectedId: string | null;
  isAdmin: boolean;
  onSelectId: (id: string) => void;
  onRefresh: () => Promise<void>;
  onError: (msg: string) => void;
}

export const ApprovalView: React.FC<ApprovalViewProps> = ({
  items,
  selectedId,
  isAdmin,
  onSelectId,
  onRefresh,
  onError,
}) => {
  const [detail, setDetail] = useState<ContentDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  const load = async (cid: string) => {
    setLoading(true);
    try {
      const d = await api.get<ContentDetail>(`/content/${cid}`);
      setDetail(d);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const fallback = items.find((i) => i.state === 'AWAITING_APPROVAL' || i.state === 'PENDING_APPROVAL') || items[0];
    if (selectedId) load(selectedId);
    else if (fallback) onSelectId(fallback.content_id);
    else setDetail(null);
  }, [selectedId, items.length]);

  const decide = async (decision: 'APPROVED' | 'REVISION_REQUESTED' | 'REJECTED') => {
    if (!detail) return;
    if ((decision === 'REVISION_REQUESTED' || decision === 'REJECTED') && !note.trim()) {
      onError('Tuliskan catatan reviewer untuk permintaan revisi atau penolakan.');
      return;
    }
    setBusy(true);
    setMsg('');
    try {
      const updated = await api.post<ContentDetail>(`/content/${detail.item.content_id}/approval`, {
        decision,
        reviewer_note: note.trim(),
      });
      setDetail(updated);
      setNote('');
      await onRefresh();
      setMsg(`Keputusan ${decision} tercatat untuk versi ${updated.item.current_version_hash.slice(0, 12)}.`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="card">
        <h2>Human Approval Dashboard (Wajib Sebelum Publikasi)</h2>
        {!isAdmin && (
          <div className="alert">
            Akun non-admin (`editor`/`viewer`) hanya dapat meninjau preview. Keputusan Approve/Reject hanya diizinkan untuk `owner` atau `admin`.
          </div>
        )}
        <div className="field">
          <label>Pilih Konten untuk Tinjauan ({items.length})</label>
          {items.length === 0 ? (
            <div className="empty-state">Belum ada konten yang dapat ditinjau.</div>
          ) : (
            <select value={selectedId || ''} onChange={(e) => onSelectId(e.target.value)}>
              {items.map((it) => (
                <option key={it.content_id} value={it.content_id}>
                  {it.state} — {it.content_id} ({it.title})
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      {msg && <div className="alert alert-success">{msg}</div>}
      {loading && <div className="alert">Memuat preview video, QC report, dan metadata...</div>}

      {detail && (
        <>
          <div className="card">
            <h3>{detail.item.title}</h3>
            <div className="mono muted">
              Status: {detail.item.state} | QC: {detail.item.qc_status}
              <br />
              Hash Versi Saat Ini: {detail.item.current_version_hash || '-'}
              <br />
              Hash Disetujui: {detail.item.approved_version_hash || 'BELUM DISETUJUI'}
            </div>

            {detail.latest_render?.output_asset_id ? (
              <div style={{ marginTop: 12 }}>
                <video
                  controls
                  style={{ width: '100%', maxHeight: 420, borderRadius: 12 }}
                  src={`/api/v1/assets/${detail.latest_render.output_asset_id}/file`}
                />
                <div className="btn-row">
                  <a
                    className="btn"
                    href={`/api/v1/assets/${detail.latest_render.output_asset_id}/file?download=true`}
                    download
                  >
                    Unduh MP4 untuk Tinjauan Lokal
                  </a>
                </div>
              </div>
            ) : (
              <div className="empty-state" style={{ marginTop: 12 }}>Video MP4 hasil render belum tersedia.</div>
            )}

            <h4 style={{ marginTop: 16 }}>Ringkasan QC Otomatis ({detail.latest_qc?.overall_status || 'PENDING'})</h4>
            {detail.latest_qc ? (
              <div className="list-item">
                {detail.latest_qc.checks.map((c, idx) => (
                  <div key={idx} className="muted" style={{ marginBottom: 4 }}>
                    <span className={`badge ${c.status === 'PASS' ? 'badge-pass' : c.status === 'FAIL' ? 'badge-fail' : 'badge-warn'}`}>
                      {c.status}
                    </span>{' '}
                    <strong>{c.name}:</strong> {c.detail}
                  </div>
                ))}
              </div>
            ) : (
              <div className="empty-state">QC Gate belum dijalankan.</div>
            )}

            <h4 style={{ marginTop: 16 }}>Metadata 4 Platform</h4>
            {detail.platform_metadata.length === 0 ? (
              <div className="empty-state">Metadata 4 platform belum dibuat.</div>
            ) : (
              <div className="grid-2">
                {detail.platform_metadata.map((m) => (
                  <div key={m.platform} className="list-item">
                    <strong>{m.platform.toUpperCase()}</strong>
                    <div>{m.title}</div>
                    <div className="muted" style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>{m.description_or_caption}</div>
                    {m.cover_asset_id && (
                      <img
                        src={`/api/v1/assets/${m.cover_asset_id}/file`}
                        alt={`Cover ${m.platform}`}
                        style={{ maxWidth: 160, marginTop: 8, borderRadius: 8, border: '1px solid var(--navy-border)' }}
                      />
                    )}
                  </div>
                ))}
              </div>
            )}

            <div className="field" style={{ marginTop: 12 }}>
              <label>Catatan Reviewer / Revisi</label>
              <textarea
                rows={3}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Catatan persetujuan, revisi, atau alasan penolakan..."
                disabled={!isAdmin}
              />
            </div>

            <div className="btn-row">
              <button className="btn btn-primary" disabled={!isAdmin || busy} onClick={() => decide('APPROVED')}>
                APPROVE VERSI INI
              </button>
              <button className="btn btn-teal" disabled={!isAdmin || busy} onClick={() => decide('REVISION_REQUESTED')}>
                MINTA REVISI
              </button>
              <button className="btn btn-danger" disabled={!isAdmin || busy} onClick={() => decide('REJECTED')}>
                TOLAK / ARSIPKAN
              </button>
            </div>
          </div>

          <div className="card">
            <h3>Riwayat Approval &amp; Audit Versi</h3>
            {detail.approvals.length === 0 ? (
              <div className="empty-state">Belum ada catatan keputusan approval.</div>
            ) : (
              detail.approvals.map((a) => (
                <div key={a.id} className="list-item">
                  <div>
                    <strong>{a.decision}</strong> oleh {a.reviewer} ({a.created_at}){' '}
                    {a.invalidated ? <span className="badge badge-warn">DI-INVALIDASI: {a.invalidated_reason}</span> : null}
                  </div>
                  <div className="mono muted">Hash: {a.approved_version_hash}</div>
                  {a.reviewer_note && <div className="muted">Catatan: {a.reviewer_note}</div>}
                </div>
              ))
            )}
          </div>
        </>
      )}
    </div>
  );
};

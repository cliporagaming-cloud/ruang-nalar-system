import React, { useState } from 'react';
import { api } from '../api/client';
import type { TopicItem } from '../types';

interface DirectorViewProps {
  topics: TopicItem[];
  canEdit: boolean;
  onRefresh: () => Promise<void>;
  onOpenContent: (contentId: string) => void;
  onError: (msg: string) => void;
}

export const DirectorView: React.FC<DirectorViewProps> = ({ topics, canEdit, onRefresh, onOpenContent, onError }) => {
  const [seedTopic, setSeedTopic] = useState('');
  const [title, setTitle] = useState('');
  const [premise, setPremise] = useState('');
  const [problem, setProblem] = useState('');
  const [concept, setConcept] = useState('');
  const [angle, setAngle] = useState('');
  const [keyMsg, setKeyMsg] = useState('');
  const [pillar, setPillar] = useState('Psikologi Diri');
  const [coverBrief, setCoverBrief] = useState<any>(null);
  const [outlineDraft, setOutlineDraft] = useState<any[] | null>(null);
  const [shortsDraft, setShortsDraft] = useState<any[] | null>(null);

  const [refTopicId, setRefTopicId] = useState<number | null>(null);
  const [claimText, setClaimText] = useState('');
  const [sourceTitle, setSourceTitle] = useState('');
  const [publisher, setPublisher] = useState('');
  const [refUrl, setRefUrl] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  const suggestBlueprint = async () => {
    if (seedTopic.trim().length < 4) {
      onError('Masukkan gagasan topik minimal 4 karakter untuk menyusun blueprint editorial.');
      return;
    }
    setBusy(true);
    setNotice('');
    try {
      const bp = await api.post<any>('/topics/suggest', {
        seed_topic: seedTopic.trim(),
        pillar,
        audience_context: problem.trim(),
      });
      setTitle(bp.title);
      setPremise(bp.premise);
      setProblem(bp.audience_problem);
      setConcept(bp.psychological_concept);
      setAngle(bp.story_angle);
      setKeyMsg(bp.key_message);
      setCoverBrief(bp.cover_brief);
      setOutlineDraft(bp.outline);
      setShortsDraft(bp.suggested_shorts);
      setNotice(
        `${bp.evidence_notice} (Kemiripan backlog: ${Math.round((bp.duplicate_similarity || 0) * 100)}%)`
      );
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const createTopic = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || title.trim().length < 5) {
      onError('Judul topik wajib minimal 5 karakter.');
      return;
    }
    setBusy(true);
    setNotice('');
    try {
      await api.post('/topics', {
        title: title.trim(),
        premise: premise.trim(),
        audience_problem: problem.trim(),
        psychological_concept: concept.trim(),
        story_angle: angle.trim(),
        key_message: keyMsg.trim(),
        pillar,
        outline: outlineDraft,
        suggested_shorts: shortsDraft,
        cover_brief: coverBrief,
      });
      setSeedTopic('');
      setTitle('');
      setPremise('');
      setProblem('');
      setConcept('');
      setAngle('');
      setKeyMsg('');
      setCoverBrief(null);
      setOutlineDraft(null);
      setShortsDraft(null);
      await onRefresh();
      setNotice('Topik berhasil disimpan ke backlog beserta cover brief & outline editorial.');
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const addRef = async (topicId: number) => {
    if (!claimText.trim() || !sourceTitle.trim() || !publisher.trim()) {
      onError('Lengkapi klaim, judul sumber, dan penerbit. Jangan mengarang referensi.');
      return;
    }
    if (refUrl.trim() && !/^https?:\/\/.+/i.test(refUrl.trim())) {
      onError('URL referensi harus diawali http:// atau https://');
      return;
    }
    setBusy(true);
    try {
      await api.post(`/topics/${topicId}/references`, {
        claim_text: claimText.trim(),
        source_title: sourceTitle.trim(),
        publisher: publisher.trim(),
        url: refUrl.trim(),
        verification_status: 'NEEDS_HUMAN_REVIEW',
      });
      setClaimText('');
      setSourceTitle('');
      setPublisher('');
      setRefUrl('');
      setRefTopicId(null);
      await onRefresh();
      setNotice('Referensi ditambahkan dengan status NEEDS_HUMAN_REVIEW.');
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const verifyRef = async (refId: number, status: 'VERIFIED' | 'UNSUPPORTED') => {
    setBusy(true);
    try {
      await api.patch(`/references/${refId}`, { verification_status: status });
      await onRefresh();
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const promoteTopic = async (topicId: number) => {
    setBusy(true);
    try {
      const detail: any = await api.post(`/topics/${topicId}/promote`, { format: 'long' });
      await onRefresh();
      onOpenContent(detail.item.content_id);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {notice && <div className="alert alert-success">{notice}</div>}

      <div className="card">
        <h2>Content Director — Penemuan &amp; Validasi Topik</h2>
        {!canEdit && (
          <div className="alert">Mode baca-saja (`viewer`): Anda dapat meninjau backlog &amp; referensi tanpa mengedit.</div>
        )}

        <div className="list-item" style={{ marginBottom: 14 }}>
          <div className="grid-2">
            <div className="field" style={{ marginBottom: 0 }}>
              <label>Asisten Ide Topik Offline (Rp0 • Evidence-Informed)</label>
              <input
                value={seedTopic}
                onChange={(e) => setSeedTopic(e.target.value)}
                placeholder="Ketik tema inti, mis: Sulit Menolak Permintaan Orang Lain"
                disabled={!canEdit || busy}
              />
            </div>
            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <button className="btn btn-teal" type="button" onClick={suggestBlueprint} disabled={!canEdit || busy}>
                Generate Blueprint Editorial (Rp0)
              </button>
            </div>
          </div>
        </div>

        <form onSubmit={createTopic}>
          <div className="grid-2">
            <div className="field">
              <label>Judul Topik</label>
              <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Contoh: Kenapa Overthinking Muncul Malam Hari?" required disabled={!canEdit} />
            </div>
            <div className="field">
              <label>Pilar Editorial</label>
              <select value={pillar} onChange={(e) => setPillar(e.target.value)} disabled={!canEdit}>
                <option>Psikologi Diri</option>
                <option>Emosi</option>
                <option>Relasi Sosial</option>
                <option>Keluarga &amp; Parenting</option>
                <option>Cinta &amp; Hubungan</option>
                <option>Pola Pikir &amp; Perilaku</option>
                <option>Kehidupan Sehari-hari</option>
              </select>
            </div>
            <div className="field">
              <label>Masalah Audiens</label>
              <input value={problem} onChange={(e) => setProblem(e.target.value)} placeholder="Pikiran sulit berhenti menjelang tidur" disabled={!canEdit} />
            </div>
            <div className="field">
              <label>Konsep Psikologi</label>
              <input value={concept} onChange={(e) => setConcept(e.target.value)} placeholder="Ruminasi kognitif &amp; kelelahan eksekutif" disabled={!canEdit} />
            </div>
            <div className="field">
              <label>Premis Utama</label>
              <input value={premise} onChange={(e) => setPremise(e.target.value)} placeholder="Kelelahan kontrol kognitif membuat emosi tertunda terasa lebih keras" disabled={!canEdit} />
            </div>
            <div className="field">
              <label>Pesan Kunci</label>
              <input value={keyMsg} onChange={(e) => setKeyMsg(e.target.value)} placeholder="Externalisasi beban pikiran sebelum tidur" disabled={!canEdit} />
            </div>
          </div>
          <div className="field">
            <label>Sudut Cerita (Story Angle)</label>
            <input value={angle} onChange={(e) => setAngle(e.target.value)} placeholder="Hangat, non-menggurui, berbasis bukti, tanpa diagnosis instan" disabled={!canEdit} />
          </div>
          <button className="btn btn-primary" type="submit" disabled={!canEdit || busy}>
            Simpan &amp; Hitung Skor Kebaruan / Duplikasi
          </button>
        </form>
      </div>

      <div className="card">
        <h3>Backlog Topik &amp; Verifikasi Klaim ({topics.length})</h3>
        {topics.length === 0 ? (
          <div className="empty-state">
            Belum ada topik di backlog. Gunakan form di atas untuk menyusun topik dan menautkan referensi riset.
          </div>
        ) : (
          topics.map((t) => (
            <div key={t.id} className="list-item">
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                <strong>{t.title}</strong>
                <span className={`badge ${t.duplicate_similarity > 0.55 ? 'badge-warn' : 'badge-pass'}`}>
                  Skor {t.total_score} • Kemiripan {Math.round(t.duplicate_similarity * 100)}%
                </span>
              </div>
              <p className="muted" style={{ margin: '6px 0' }}>
                {t.pillar} • {t.psychological_concept || 'Umum'} • Premis: {t.premise}
              </p>
              {t.cover_brief && t.cover_brief.headline_focus && (
                <div className="muted" style={{ marginBottom: 6 }}>
                  <strong>Cover Brief:</strong> {t.cover_brief.visual_style} — Fokus: &ldquo;{t.cover_brief.headline_focus}&rdquo;
                </div>
              )}
              <div className="muted" style={{ marginBottom: 8 }}>
                Referensi ({t.references.length}):
                {t.references.length === 0 && <span> Belum ada referensi terpasang.</span>}
                {t.references.map((r) => (
                  <div key={r.id} style={{ marginTop: 6, paddingLeft: 10, borderLeft: '2px solid var(--teal)' }}>
                    <div>{r.claim_text} — <em>{r.source_title} ({r.publisher})</em></div>
                    <div className="btn-row">
                      <span className={`badge ${r.verification_status === 'VERIFIED' ? 'badge-pass' : r.verification_status === 'UNSUPPORTED' ? 'badge-fail' : 'badge-warn'}`}>
                        {r.verification_status}
                      </span>
                      {canEdit && r.verification_status !== 'VERIFIED' && (
                        <button className="btn" onClick={() => verifyRef(r.id, 'VERIFIED')}>Tandai Terverifikasi</button>
                      )}
                      {canEdit && r.verification_status !== 'UNSUPPORTED' && (
                        <button className="btn btn-danger" onClick={() => verifyRef(r.id, 'UNSUPPORTED')}>Tandai Tidak Didukung</button>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              {canEdit && refTopicId === t.id && (
                <div className="card" style={{ marginTop: 10 }}>
                  <h4>Tambah Referensi Riset (Tanpa Mengarang)</h4>
                  <div className="field"><label>Klaim Spesifik</label><input value={claimText} onChange={(e) => setClaimText(e.target.value)} /></div>
                  <div className="grid-2">
                    <div className="field"><label>Judul Sumber / Studi</label><input value={sourceTitle} onChange={(e) => setSourceTitle(e.target.value)} /></div>
                    <div className="field"><label>Penerbit / Jurnal / Institusi</label><input value={publisher} onChange={(e) => setPublisher(e.target.value)} /></div>
                  </div>
                  <div className="field"><label>URL Sumber</label><input value={refUrl} onChange={(e) => setRefUrl(e.target.value)} placeholder="https://..." /></div>
                  <div className="btn-row">
                    <button className="btn btn-primary" onClick={() => addRef(t.id)} disabled={busy}>Simpan Referensi</button>
                    <button className="btn" onClick={() => setRefTopicId(null)}>Batal</button>
                  </div>
                </div>
              )}

              {canEdit && (
                <div className="btn-row">
                  <button className="btn" onClick={() => setRefTopicId(refTopicId === t.id ? null : t.id)}>+ Referensi Riset</button>
                  <button className="btn btn-teal" onClick={() => promoteTopic(t.id)} disabled={busy}>
                    Buat Proyek Video Panjang (Long)
                  </button>
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
};

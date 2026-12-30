import React, { useEffect, useState } from 'react';
import { api } from '../api/client';

export const AssetsView: React.FC<{ canEdit: boolean; onError: (m: string) => void }> = ({ canEdit, onError }) => {
  const [data, setData] = useState<{ items: any[]; summary: any }>({ items: [], summary: {} });
  const [loading, setLoading] = useState(false);
  const [category, setCategory] = useState('');
  const [query, setQuery] = useState('');
  const [uploadCat, setUploadCat] = useState('image');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (category) qs.set('category', category);
      if (query) qs.set('q', query);
      const res = await api.get<{ items: any[]; summary: any }>(`/assets?${qs.toString()}`);
      setData(res);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [category]);

  const upload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setMsg('');
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('category', uploadCat);
      fd.append('is_reusable', 'true');
      await api.upload('/assets/upload', fd);
      await load();
      setMsg(`Aset '${file.name}' berhasil diunggah.`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const scanAssets = async () => {
    setBusy(true);
    try {
      const res: any = await api.post('/assets/scan', {});
      await load();
      setMsg(`Scan integritas selesai: ${res.missing_files ?? 0} file hilang, ${res.duplicate_hashes ?? 0} duplikat hash.`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {msg && <div className="alert alert-success">{msg}</div>}
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <h2>Pustaka Media &amp; Aset</h2>
          <button className="btn" onClick={scanAssets} disabled={busy}>Scan Integritas File</button>
        </div>
        <div className="stat-grid">
          <div className="stat-box"><div className="stat-val">{data.summary.total_assets ?? 0}</div><div className="stat-lbl">Total Aset</div></div>
          <div className="stat-box"><div className="stat-val">{Math.round((data.summary.total_size_bytes || 0) / 1024)} KB</div><div className="stat-lbl">Penggunaan Storage</div></div>
          <div className="stat-box"><div className="stat-val">{data.summary.duplicate_hashes ?? 0}</div><div className="stat-lbl">Duplikat SHA-256</div></div>
          <div className="stat-box"><div className="stat-val">{data.summary.missing_files ?? 0}</div><div className="stat-lbl">File Hilang</div></div>
        </div>

        <div className="grid-2">
          <div className="field">
            <label>Unggah Aset Baru</label>
            <div style={{ display: 'flex', gap: 8 }}>
              <select value={uploadCat} onChange={(e) => setUploadCat(e.target.value)} disabled={!canEdit}>
                <option value="image">Image / Vector</option>
                <option value="audio">Audio</option>
                <option value="video">Video</option>
                <option value="font">Font</option>
                <option value="cover">Cover</option>
              </select>
              <input type="file" onChange={upload} disabled={!canEdit || busy} />
            </div>
          </div>
          <div className="field">
            <label>Filter &amp; Pencarian</label>
            <div style={{ display: 'flex', gap: 8 }}>
              <select value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">Semua Kategori</option>
                <option value="audio">Audio</option>
                <option value="video">Video</option>
                <option value="cover">Cover</option>
                <option value="image">Image</option>
                <option value="subtitle">Subtitle</option>
              </select>
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Cari nama file..." />
              <button className="btn" onClick={load}>Cari</button>
            </div>
          </div>
        </div>
      </div>

      <div className="card">
        {loading && <div className="alert">Memuat daftar aset...</div>}
        {data.items.length === 0 ? (
          <div className="empty-state">Belum ada aset media pada filter ini.</div>
        ) : (
          data.items.map((a) => (
            <div key={a.asset_id} className="list-item">
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                <strong>{a.filename}</strong>
                <span className={`badge ${a.is_missing ? 'badge-fail' : 'badge-pass'}`}>
                  {a.category} • {Math.round(a.size_bytes / 1024)} KB {a.is_missing ? '• HILANG' : ''}
                </span>
              </div>
              <div className="mono muted">{a.asset_id} | SHA256: {a.sha256.slice(0, 16)}...</div>
              {a.category === 'cover' || a.category === 'image' ? (
                <img src={`/api/v1/assets/${a.asset_id}/file`} alt={a.filename} style={{ maxWidth: 160, marginTop: 8, borderRadius: 8 }} />
              ) : null}
            </div>
          ))
        )}
      </div>
    </div>
  );
};

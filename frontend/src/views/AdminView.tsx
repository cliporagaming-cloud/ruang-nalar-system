import React, { useEffect, useState } from 'react';
import { api } from '../api/client';

export const AdminView: React.FC<{
  isAdmin: boolean;
  health: any;
  onRefresh: () => Promise<void>;
  onError: (m: string) => void;
}> = ({ isAdmin, health, onRefresh, onError }) => {
  const [integrations, setIntegrations] = useState<any[]>([]);
  const [backups, setBackups] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [errorLogs, setErrorLogs] = useState<any[]>([]);
  const [users, setUsers] = useState<any[]>([]);
  const [settings, setSettings] = useState<Record<string, any>>({});
  const [cloudInfo, setCloudInfo] = useState<any>(null);
  const [quotaInfo, setQuotaInfo] = useState<any>(null);

  const [limitRenderMins, setLimitRenderMins] = useState('1800');
  const [limitStorageMb, setLimitStorageMb] = useState('9500');
  const [limitMaxUploadMb, setLimitMaxUploadMb] = useState('50');
  const [limitConcurrent, setLimitConcurrent] = useState('1');

  const [newUser, setNewUser] = useState('');
  const [newPass, setNewPass] = useState('');
  const [newRole, setNewRole] = useState('editor');
  const [csvImport, setCsvImport] = useState('');
  const [conflictPolicy, setConflictPolicy] = useState('db_wins');
  const [syncMsg, setSyncMsg] = useState('');
  const [busy, setBusy] = useState(false);

  const load = async () => {
    if (!isAdmin) return;
    try {
      const [integ, bkp, aud, err, usr, cfg, cld, qta] = await Promise.all([
        api.get<any[]>('/admin/integrations'),
        api.get<any[]>('/admin/backups'),
        api.get<any[]>('/admin/logs/audit?limit=25'),
        api.get<any[]>('/admin/logs/errors?limit=25'),
        api.get<any[]>('/admin/users'),
        api.get<Record<string, any>>('/admin/settings'),
        api.get<any>('/cloud/providers'),
        api.get<any>('/quota/status'),
      ]);
      setIntegrations(integ);
      setBackups(bkp);
      setAuditLogs(aud);
      setErrorLogs(err);
      setUsers(usr);
      setSettings(cfg);
      setCloudInfo(cld);
      setQuotaInfo(qta);
      if (qta?.limits) {
        setLimitRenderMins(String(qta.limits.monthly_render_minutes_limit));
        setLimitStorageMb(String(qta.limits.storage_quota_mb));
        setLimitMaxUploadMb(String(qta.limits.max_upload_mb));
        setLimitConcurrent(String(qta.limits.max_concurrent_renders));
      }
    } catch (e: any) {
      onError(e.message);
    }
  };

  useEffect(() => {
    load();
  }, [isAdmin]);

  if (!isAdmin) {
    return (
      <div className="card">
        <h2>Kontrol Admin &amp; Sistem</h2>
        <div className="alert">Hanya akun ber-role `owner` atau `admin` yang memiliki izin mengakses panel admin, kredensial, user RBAC, dan backup.</div>
      </div>
    );
  }

  const toggleIntegration = async (prov: string, enabled: boolean) => {
    setBusy(true);
    try {
      await api.put(`/admin/integrations/${prov}`, { enabled });
      await load();
      setSyncMsg(`Status integrasi ${prov} diperbarui.`);
    } catch (e: any) {
      onError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const testIntegration = async (prov: string) => {
    setBusy(true);
    try {
      await api.post(`/admin/integrations/${prov}/test`, {});
      await load();
    } catch (e: any) {
      onError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const saveQuotaLimits = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.put('/quota/limits', {
        monthly_render_minutes_limit: Number(limitRenderMins),
        storage_quota_mb: Number(limitStorageMb),
        max_upload_mb: Number(limitMaxUploadMb),
        max_concurrent_renders: Number(limitConcurrent),
      });
      await load();
      await onRefresh();
      setSyncMsg('Kebijakan kuota Rp0 diperbarui (auto-upgrade berbayar tetap dikunci nonaktif).');
    } catch (e: any) {
      onError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const createBackup = async () => {
    setBusy(true);
    try {
      await api.post('/admin/backups', {});
      await load();
      setSyncMsg('Backup database & konfigurasi teredaksi selesai diverifikasi.');
    } catch (e: any) {
      onError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const exportControlCenter = async () => {
    setBusy(true);
    try {
      const res: any = await api.post('/workspace/export', {});
      setSyncMsg(`Export Control Center berhasil (${res.records_exported} item) ke ${res.export_dir}`);
    } catch (e: any) {
      onError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const importControlCenter = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!csvImport.trim()) {
      onError('Tempel konten CSV Content Calendar terlebih dahulu.');
      return;
    }
    setBusy(true);
    try {
      const res: any = await api.post('/workspace/import', {
        csv_text: csvImport,
        conflict_policy: conflictPolicy,
      });
      setCsvImport('');
      await onRefresh();
      await load();
      setSyncMsg(`CSV diimpor: ${res.imported} baru, ${res.conflicts?.length || 0} konflik (${conflictPolicy}).`);
    } catch (e: any) {
      onError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const createUser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newUser.trim().length < 3 || newPass.length < 8) {
      onError('Username minimal 3 karakter dan password minimal 8 karakter.');
      return;
    }
    setBusy(true);
    try {
      await api.post('/admin/users', { username: newUser.trim(), password: newPass, role: newRole });
      setNewUser('');
      setNewPass('');
      await load();
      setSyncMsg(`Pengguna '${newUser.trim()}' (${newRole}) dibuat.`);
    } catch (e: any) {
      onError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const resolveErr = async (id: number) => {
    setBusy(true);
    try {
      await api.post(`/admin/logs/errors/${id}/resolve`, {});
      await load();
    } catch (e: any) {
      onError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {syncMsg && <div className="alert alert-success">{syncMsg}</div>}

      <div className="card">
        <h2>Informasi Sistem, Cloud Abstraction &amp; Kuota Rp0</h2>
        <div className="btn-row">
          <span className="badge badge-pass">Versi: {health?.version || '3.1.0'}</span>
          <span className="badge">Migrasi DB: {(health?.migrations_applied || []).join(', ') || '-'}</span>
          <span className="badge">Users Aktif: {health?.active_users ?? '-'}</span>
          <span className="badge">Compute: {cloudInfo?.active?.compute_provider || 'local'}</span>
          <span className="badge">Storage: {cloudInfo?.active?.storage?.provider || 'local'}</span>
          <span className="badge badge-warn">
            Zero Cost: {String(settings?.zero_cost_policy?.value ?? true)} | Paid Services: {String(settings?.allow_paid_services?.value ?? false)}
          </span>
        </div>

        <form onSubmit={saveQuotaLimits} className="grid-2" style={{ marginTop: 14 }}>
          <div className="field"><label>Batas Menit Render / Bulan</label><input type="number" min="1" value={limitRenderMins} onChange={(e) => setLimitRenderMins(e.target.value)} /></div>
          <div className="field"><label>Batas Storage Gratis (MB)</label><input type="number" min="10" value={limitStorageMb} onChange={(e) => setLimitStorageMb(e.target.value)} /></div>
          <div className="field"><label>Batas Upload Tunggal (MB)</label><input type="number" min="1" value={limitMaxUploadMb} onChange={(e) => setLimitMaxUploadMb(e.target.value)} /></div>
          <div className="field"><label>Maks Concurrent Render Jobs</label><input type="number" min="1" max="4" value={limitConcurrent} onChange={(e) => setLimitConcurrent(e.target.value)} /></div>
          <div className="btn-row">
            <button className="btn btn-primary" type="submit" disabled={busy}>Simpan Batas Kuota Rp0</button>
            {quotaInfo?.quota_paused && (
              <button
                className="btn btn-teal"
                type="button"
                disabled={busy}
                onClick={async () => {
                  await api.post('/quota/resume', {});
                  await load();
                  await onRefresh();
                  setSyncMsg('Kuota dilanjutkan.');
                }}
              >
                Resume Antrean
              </button>
            )}
          </div>
        </form>
      </div>

      {cloudInfo?.catalog && (
        <div className="card">
          <h3>Evaluasi Provider Cloud Gratis (Berdasarkan Dokumentasi Resmi)</h3>
          <div className="table-scroll">
            <table className="rn-table">
              <thead>
                <tr>
                  <th>Provider</th>
                  <th>Peran</th>
                  <th>Kartu Kredit?</th>
                  <th>Kapasitas Shorts</th>
                  <th>Kapasitas Long 10-20m</th>
                </tr>
              </thead>
              <tbody>
                {cloudInfo.catalog.map((c: any) => (
                  <tr key={c.id}>
                    <td><strong>{c.name}</strong></td>
                    <td>{c.role}</td>
                    <td>
                      <span className={`badge ${c.requires_credit_card ? 'badge-fail' : 'badge-pass'}`}>
                        {c.requires_credit_card ? 'WAJIB KARTU' : 'Rp0 Tanpa Kartu'}
                      </span>
                    </td>
                    <td>{c.render_capability?.shorts_45_60s || '-'}</td>
                    <td>{c.render_capability?.long_10_20m || '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="card">
        <h3>Manajemen Pengguna &amp; Izin Peran (RBAC)</h3>
        <form onSubmit={createUser} className="grid-2" style={{ marginBottom: 12 }}>
          <div className="field"><label>Username Baru</label><input value={newUser} onChange={(e) => setNewUser(e.target.value)} placeholder="editor_nalar" /></div>
          <div className="field"><label>Password (min 8 karakter)</label><input type="password" value={newPass} onChange={(e) => setNewPass(e.target.value)} /></div>
          <div className="field">
            <label>Role</label>
            <select value={newRole} onChange={(e) => setNewRole(e.target.value)}>
              <option value="editor">editor (Produksi, Audio, Render, QC — tanpa Approve/Publish)</option>
              <option value="viewer">viewer (Baca saja)</option>
              <option value="admin">admin (Approval, Publish, Admin)</option>
            </select>
          </div>
          <div style={{ display: 'flex', alignItems: 'flex-end' }}>
            <button className="btn btn-primary" type="submit" disabled={busy}>Tambah Pengguna</button>
          </div>
        </form>
        {users.map((u) => (
          <div key={u.id} className="list-item" style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
            <div>
              <strong>{u.username}</strong> — role: <span className="badge">{u.role}</span>{' '}
              <span className={`badge ${u.is_active ? 'badge-pass' : 'badge-fail'}`}>{u.is_active ? 'AKTIF' : 'NONAKTIF'}</span>
            </div>
            {u.role !== 'owner' && (
              <button
                className="btn"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await api.patch(`/admin/users/${u.id}`, { is_active: !u.is_active });
                    await load();
                  } catch (e: any) {
                    onError(e.message);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                {u.is_active ? 'Nonaktifkan' : 'Aktifkan'}
              </button>
            )}
          </div>
        ))}
      </div>

      <div className="card">
        <h3>Status Integrasi &amp; Kredensial (Teredaksi)</h3>
        {integrations.map((i) => (
          <div key={i.provider} className="list-item">
            <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
              <strong>{i.display_name}</strong>
              <span className={`badge ${i.status === 'CONNECTED' ? 'badge-pass' : i.status === 'FAILED' || i.status === 'EXPIRED' ? 'badge-fail' : 'badge-warn'}`}>
                {i.status}
              </span>
            </div>
            <div className="muted" style={{ marginTop: 4 }}>{i.last_test_result || 'Belum diuji.'}</div>
            {i.fields.length > 0 && (
              <div className="mono muted" style={{ marginTop: 6 }}>
                {i.fields.map((f: any) => (
                  <div key={f.env}>
                    {f.env}: {f.configured ? f.masked_value : 'BELUM DISETEL (.env)'}
                  </div>
                ))}
              </div>
            )}
            <div className="btn-row">
              {i.provider !== 'google_ai_studio_manual' && (
                <button className="btn" disabled={busy} onClick={() => toggleIntegration(i.provider, !i.enabled)}>
                  {i.enabled ? 'Disable' : 'Enable'}
                </button>
              )}
              <button className="btn btn-teal" disabled={busy} onClick={() => testIntegration(i.provider)}>
                Uji Konfigurasi
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="grid-2">
        <div className="card">
          <h3>Google Workspace / Control Center</h3>
          <p className="muted">Database aplikasi adalah sumber kebenaran kanonis. Workbook `.xlsx` &amp; CSV disinkronkan secara terkontrol.</p>
          <button className="btn btn-primary" disabled={busy} onClick={exportControlCenter}>
            Export Control Center (.xlsx &amp; CSV)
          </button>
          <form onSubmit={importControlCenter} style={{ marginTop: 14 }}>
            <div className="field">
              <label>Impor CSV Content Calendar (Konflik: {conflictPolicy})</label>
              <textarea
                rows={3}
                value={csvImport}
                onChange={(e) => setCsvImport(e.target.value)}
                placeholder="Tempel CSV dengan header Content ID,Tanggal,Format,Judul / Topik,..."
              />
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <select value={conflictPolicy} onChange={(e) => setConflictPolicy(e.target.value)} style={{ maxWidth: 220 }}>
                <option value="db_wins">db_wins (DB Kanonis Menang)</option>
                <option value="update_title_only">update_title_only (Draft saja)</option>
              </select>
              <button className="btn" type="submit" disabled={busy}>Impor CSV Terkontrol</button>
            </div>
          </form>
        </div>

        <div className="card">
          <h3>Backup &amp; Recovery ({backups.length})</h3>
          <button className="btn btn-primary" disabled={busy} onClick={createBackup}>
            Buat Backup Sekarang
          </button>
          <div style={{ marginTop: 10 }}>
            {backups.length === 0 ? (
              <div className="empty-state">Belum ada arsip backup. Buat backup SQLite + config teredaksi di atas.</div>
            ) : (
              backups.map((b) => (
                <div key={b.id} className="list-item">
                  <div className="mono">{b.filename} ({Math.round(b.size_bytes / 1024)} KB)</div>
                  <div className="btn-row">
                    <span className={`badge ${b.verified ? 'badge-pass' : 'badge-warn'}`}>
                      {b.verified ? 'VERIFIED' : 'UNVERIFIED'}
                    </span>
                    <button
                      className="btn"
                      disabled={busy}
                      onClick={async () => {
                        setBusy(true);
                        try {
                          const r: any = await api.post(`/admin/backups/${b.id}/verify`, {});
                          await load();
                          setSyncMsg(r.ok ? `Backup #${b.id} valid (SHA-256 cocok).` : `Verifikasi gagal: ${r.error}`);
                        } catch (e: any) {
                          onError(e.message);
                        } finally {
                          setBusy(false);
                        }
                      }}
                    >
                      Verifikasi
                    </button>
                    <button
                      className="btn btn-danger"
                      disabled={busy}
                      onClick={async () => {
                        setBusy(true);
                        try {
                          await api.post(`/admin/backups/${b.id}/restore`, {});
                          await onRefresh();
                          await load();
                          setSyncMsg(`Database dipulihkan dari backup #${b.id}.`);
                        } catch (e: any) {
                          onError(e.message);
                        } finally {
                          setBusy(false);
                        }
                      }}
                    >
                      Restore DB
                    </button>
                    <a className="btn" href={`/api/v1/admin/backups/${b.id}/download`}>
                      Unduh ZIP
                    </a>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h3>Error Log ({errorLogs.length})</h3>
          {errorLogs.length === 0 ? (
            <div className="empty-state">Tidak ada error sistem tercatat.</div>
          ) : (
            errorLogs.map((e) => (
              <div key={e.id} className="list-item">
                <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                  <div><strong>[{e.component}]</strong> {e.message}</div>
                  <span className={`badge ${e.resolved ? 'badge-pass' : 'badge-fail'}`}>{e.resolved ? 'RESOLVED' : 'OPEN'}</span>
                </div>
                <div className="muted">{e.created_at}</div>
                {!e.resolved && (
                  <button className="btn" style={{ marginTop: 6 }} disabled={busy} onClick={() => resolveErr(e.id)}>
                    Tandai Selesai
                  </button>
                )}
              </div>
            ))
          )}
        </div>
        <div className="card">
          <h3>Audit Log ({auditLogs.length})</h3>
          {auditLogs.length === 0 ? (
            <div className="empty-state">Belum ada jejak audit.</div>
          ) : (
            auditLogs.map((a) => (
              <div key={a.id} className="list-item">
                <div><strong>{a.action}</strong> ({a.entity_type}: {a.entity_id})</div>
                <div className="muted">{a.actor} • {a.created_at}</div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};

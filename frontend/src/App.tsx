import React, { useEffect, useState } from 'react';
import { api } from './api/client';
import type { ContentItem, TopicItem, UserInfo } from './types';
import { DashboardView } from './views/DashboardView';
import { DirectorView } from './views/DirectorView';
import { StudioView } from './views/StudioView';
import { RenderCenterView } from './views/RenderCenterView';
import { ApprovalView } from './views/ApprovalView';
import { AssetsView } from './views/AssetsView';
import { SchedulePublishView } from './views/SchedulePublishView';
import { AnalyticsView } from './views/AnalyticsView';
import { AdminView } from './views/AdminView';

const TABS = [
  { id: 'dashboard', path: '/', label: 'Beranda', icon: '⌂' },
  { id: 'director', path: '/director', label: 'Director', icon: '✦' },
  { id: 'studio', path: '/studio', label: 'Produksi', icon: '🎬' },
  { id: 'renders', path: '/renders', label: 'Render', icon: '⚙' },
  { id: 'approval', path: '/approval', label: 'Approval', icon: '✓' },
  { id: 'publish', path: '/publish', label: 'Jadwal & Publish', icon: '🗓' },
  { id: 'assets', path: '/assets', label: 'Aset', icon: '🗂' },
  { id: 'analytics', path: '/analytics', label: 'Analitik', icon: '📊' },
  { id: 'admin', path: '/admin', label: 'Admin', icon: '🔐' },
] as const;

const PRIMARY_MOBILE_TABS = ['dashboard', 'director', 'studio', 'renders'] as const;

function tabFromPath(pathname: string): string {
  const clean = pathname.replace(/\/+$/, '') || '/';
  const found = TABS.find((t) => t.path === clean);
  return found ? found.id : 'dashboard';
}

export const App: React.FC = () => {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [loadingData, setLoadingData] = useState(false);
  const [username, setUsername] = useState('owner');
  const [password, setPassword] = useState('');
  const [tab, setTab] = useState<string>(() => tabFromPath(window.location.pathname));
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [installPrompt, setInstallPrompt] = useState<any>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState('');

  const [health, setHealth] = useState<any>(null);
  const [topics, setTopics] = useState<TopicItem[]>([]);
  const [items, setItems] = useState<ContentItem[]>([]);
  const [slots, setSlots] = useState<any[]>([]);
  const [queue, setQueue] = useState<any[]>([]);
  const [manualTasks, setManualTasks] = useState<any[]>([]);

  const navigate = (nextTab: string) => {
    const def = TABS.find((t) => t.id === nextTab) || TABS[0];
    setTab(def.id);
    setDrawerOpen(false);
    if (window.location.pathname !== def.path) {
      window.history.pushState({ tab: def.id }, '', def.path);
    }
  };

  useEffect(() => {
    const onPop = () => setTab(tabFromPath(window.location.pathname));
    window.addEventListener('popstate', onPop);
    const onInstall = (e: Event) => {
      e.preventDefault();
      setInstallPrompt(e);
    };
    window.addEventListener('beforeinstallprompt', onInstall);
    return () => {
      window.removeEventListener('popstate', onPop);
      window.removeEventListener('beforeinstallprompt', onInstall);
    };
  }, []);

  const refreshAll = async () => {
    setLoadingData(true);
    try {
      const [h, t, c, s, q, mt] = await Promise.all([
        api.get('/system/health'),
        api.get<TopicItem[]>('/topics'),
        api.get<ContentItem[]>('/content'),
        api.get<any[]>('/scheduler/slots'),
        api.get<any[]>('/publishing/queue'),
        api.get<any[]>('/manual-tasks'),
      ]);
      setHealth(h);
      setTopics(t);
      setItems(c);
      setSlots(s);
      setQueue(q);
      setManualTasks(mt);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoadingData(false);
    }
  };

  useEffect(() => {
    api
      .get<{ user: UserInfo }>('/auth/me')
      .then((r) => {
        setUser(r.user);
        refreshAll();
      })
      .catch(() => setUser(null))
      .finally(() => setCheckingAuth(false));
  }, []);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    if (!username.trim() || !password) {
      setError('Username dan password wajib diisi.');
      return;
    }
    try {
      const res = await api.post<{ user: UserInfo }>('/auth/login', { username: username.trim(), password });
      setUser(res.user);
      setPassword('');
      await refreshAll();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleLogout = async () => {
    await api.post('/auth/logout');
    setUser(null);
  };

  const triggerPwaInstall = async () => {
    if (!installPrompt) return;
    await installPrompt.prompt();
    setInstallPrompt(null);
  };

  if (checkingAuth) {
    return (
      <div className="app-shell" style={{ alignItems: 'center', justifyContent: 'center' }}>
        <div className="card" style={{ textAlign: 'center' }}>
          <div className="brand-title" style={{ justifyContent: 'center', marginBottom: 8 }}>
            <span className="brand-dot" /> RUANG NALAR V3.1
          </div>
          <p className="muted">Memverifikasi sesi dan koneksi backend...</p>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="app-shell" style={{ alignItems: 'center', justifyContent: 'center', padding: 16 }}>
        <div className="card" style={{ width: '100%', maxWidth: 420 }}>
          <div className="brand-title" style={{ marginBottom: 12 }}>
            <span className="brand-dot" /> RUANG NALAR V3.1 MOBILE CLOUD
          </div>
          <p className="muted">Masuk dari Android Chrome untuk mengendalikan produksi, cloud render, QC, dan approval.</p>
          {error && <div className="alert alert-error">{error}</div>}
          <form onSubmit={handleLogin}>
            <div className="field">
              <label>Username</label>
              <input value={username} onChange={(e) => setUsername(e.target.value)} required autoComplete="username" />
            </div>
            <div className="field">
              <label>Password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                autoComplete="current-password"
              />
            </div>
            <button className="btn btn-primary" type="submit" style={{ width: '100%' }}>
              Masuk ke Control Center
            </button>
          </form>
        </div>
      </div>
    );
  }

  const isAdmin = user.role === 'owner' || user.role === 'admin';
  const canEdit = user.role === 'owner' || user.role === 'admin' || user.role === 'editor';
  const pendingApprovalCnt = items.filter((i) => i.state === 'AWAITING_APPROVAL' || i.state === 'PENDING_APPROVAL').length;
  const secondaryTabs = TABS.filter((t) => !(PRIMARY_MOBILE_TABS as readonly string[]).includes(t.id));
  const isSecondaryActive = secondaryTabs.some((t) => t.id === tab);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-title">
          <span className="brand-dot" />
          <span>RUANG NALAR V3.1</span>
          <span className="badge">Rp0 Cloud</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          {installPrompt && (
            <button className="btn btn-teal" onClick={triggerPwaInstall} style={{ minHeight: 38, padding: '6px 10px' }}>
              Pasang PWA
            </button>
          )}
          {loadingData && <span className="badge badge-warn">Sync...</span>}
          <span className="muted">{user.username}</span>
          <button className="btn" onClick={handleLogout} style={{ minHeight: 38, padding: '6px 10px' }}>
            Keluar
          </button>
        </div>
      </header>

      <div className="layout-body">
        <aside className="desktop-nav">
          {TABS.map((t) => (
            <button key={t.id} className={`nav-btn ${tab === t.id ? 'active' : ''}`} onClick={() => navigate(t.id)}>
              <span>{t.icon}</span>
              <span>{t.label}</span>
            </button>
          ))}
        </aside>

        <main className="main-content">
          {error && (
            <div className="alert alert-error" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <span>{error}</span>
              <button className="btn" onClick={() => setError('')} style={{ minHeight: 32, padding: '4px 10px' }}>Tutup</button>
            </div>
          )}

          {tab === 'dashboard' && (
            <DashboardView
              health={health}
              items={items}
              slots={slots}
              queue={queue}
              manualTasks={manualTasks}
              loading={loadingData}
              onSelectContent={(cid, target) => {
                setSelectedId(cid);
                navigate(target);
              }}
              onNavigate={navigate}
            />
          )}
          {tab === 'director' && (
            <DirectorView
              topics={topics}
              canEdit={canEdit}
              onRefresh={refreshAll}
              onOpenContent={(cid) => {
                setSelectedId(cid);
                navigate('studio');
              }}
              onError={setError}
            />
          )}
          {tab === 'studio' && (
            <StudioView
              items={items}
              selectedId={selectedId}
              canEdit={canEdit}
              onSelectId={setSelectedId}
              onRefresh={refreshAll}
              onNavigate={navigate}
              onError={setError}
            />
          )}
          {tab === 'renders' && (
            <RenderCenterView
              canEdit={canEdit}
              isAdmin={isAdmin}
              onRefresh={refreshAll}
              onError={setError}
            />
          )}
          {tab === 'approval' && (
            <ApprovalView
              items={items}
              selectedId={selectedId}
              isAdmin={isAdmin}
              onSelectId={setSelectedId}
              onRefresh={refreshAll}
              onError={setError}
            />
          )}
          {tab === 'publish' && (
            <SchedulePublishView
              items={items}
              slots={slots}
              queue={queue}
              manualTasks={manualTasks}
              isAdmin={isAdmin}
              onRefresh={refreshAll}
              onError={setError}
            />
          )}
          {tab === 'assets' && <AssetsView canEdit={canEdit} onError={setError} />}
          {tab === 'analytics' && <AnalyticsView items={items} canEdit={canEdit} onError={setError} />}
          {tab === 'admin' && <AdminView isAdmin={isAdmin} health={health} onRefresh={refreshAll} onError={setError} />}
        </main>
      </div>

      {drawerOpen && (
        <div className="mobile-drawer-backdrop" onClick={() => setDrawerOpen(false)}>
          <div className="mobile-drawer" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <strong>Menu Control Center V3.1</strong>
              <button className="btn" onClick={() => setDrawerOpen(false)} style={{ minHeight: 36, padding: '4px 10px' }}>
                Tutup
              </button>
            </div>
            <div className="drawer-grid">
              {secondaryTabs.map((t) => (
                <button
                  key={t.id}
                  className={`nav-btn ${tab === t.id ? 'active' : ''}`}
                  style={{ border: '1px solid var(--navy-border)', justifyContent: 'space-between' }}
                  onClick={() => navigate(t.id)}
                >
                  <span>{t.icon} {t.label}</span>
                  {t.id === 'approval' && pendingApprovalCnt > 0 && (
                    <span className="badge badge-warn">{pendingApprovalCnt}</span>
                  )}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      <nav className="mobile-nav" aria-label="Navigasi Mobile Android">
        {TABS.filter((t) => (PRIMARY_MOBILE_TABS as readonly string[]).includes(t.id)).map((t) => (
          <button key={t.id} className={`nav-btn ${tab === t.id && !drawerOpen ? 'active' : ''}`} onClick={() => navigate(t.id)}>
            <span style={{ fontSize: '1rem' }}>{t.icon}</span>
            <span>{t.label}</span>
          </button>
        ))}
        <button
          className={`nav-btn ${drawerOpen || isSecondaryActive ? 'active' : ''}`}
          onClick={() => setDrawerOpen((v) => !v)}
        >
          <span style={{ fontSize: '1rem' }}>☰</span>
          <span>Menu{pendingApprovalCnt > 0 ? ` (${pendingApprovalCnt})` : ''}</span>
        </button>
      </nav>
    </div>
  );
};

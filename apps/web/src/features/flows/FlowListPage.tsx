import { useEffect, useState } from 'react';
import type { Page } from '../../app/App';
import { Sidebar } from '../../components/layout/Sidebar';
import { MobileTopbar } from '../../components/layout/MobileTopbar';
import { IconPlus, IconTrash } from '../../components/icons';
import { api, ApiError } from '../../lib/api';
import type { ChannelConfig, Tenant, User, WhatsAppFlow } from '../../lib/types';

export function FlowListPage({ ready, tenant, user, page, onNavigate, onEditFlow }: {
  ready: boolean;
  tenant: Tenant | null;
  user: User;
  page: Page;
  onNavigate: (page: Page) => void;
  onEditFlow: (id: string) => void;
}) {
  const [flows, setFlows] = useState<WhatsAppFlow[]>([]);
  const [channels, setChannels] = useState<ChannelConfig[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState('');
  const [newChannelId, setNewChannelId] = useState('');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [publishing, setPublishing] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'bad'; text: string } | null>(null);

  const loadFlows = () => {
    api.get<WhatsAppFlow[]>('/api/wa-flows').then(setFlows).catch(() => {}).finally(() => setLoading(false));
  };

  useEffect(() => {
    if (!ready) return;
    loadFlows();
    api.get<ChannelConfig[]>('/api/settings/channels').then((chs) => {
      setChannels(chs.filter((c) => c.type === 'whatsapp'));
      const wa = chs.find((c) => c.type === 'whatsapp');
      if (wa) setNewChannelId(wa.id);
    }).catch(() => {});
  }, [ready]);

  const handleCreate = async () => {
    if (!newName.trim() || !newChannelId) return;
    try {
      const flow = await api.post<WhatsAppFlow>('/api/wa-flows', { channel_id: newChannelId, name: newName.trim() });
      setShowCreate(false);
      setNewName('');
      onEditFlow(flow.id);
    } catch { /* ignore */ }
  };

  const handleDelete = async (id: string) => {
    if (!confirm('¿Eliminar este flow?')) return;
    await api.delete(`/api/wa-flows/${id}`);
    loadFlows();
  };

  const handlePublish = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    if (!confirm('¿Publicar este flow en Meta? Una vez publicado no se puede editar.')) return;
    setPublishing(id);
    setMsg(null);
    try {
      await api.post(`/api/wa-flows/${id}/publish`);
      setMsg({ kind: 'ok', text: 'Flow publicado exitosamente en Meta.' });
      loadFlows();
    } catch (err: unknown) {
      let text = 'Error al publicar el flow.';
      if (err instanceof ApiError) {
        text = err.message;
        const d = err.detail as Record<string, unknown> | undefined;
        if (d && Array.isArray(d.errors)) text += ':\n• ' + (d.errors as string[]).join('\n• ');
      } else if (err instanceof Error) {
        text = err.message;
      }
      setMsg({ kind: 'bad', text });
    } finally {
      setPublishing(null);
    }
  };

  const statusLabel: Record<string, string> = { draft: 'Borrador', published: 'Publicado', deprecated: 'Deprecado' };
  const statusColor: Record<string, string> = { draft: 'var(--mu)', published: 'var(--ok)', deprecated: 'var(--bad)' };

  return (
    <div className="app">
      <Sidebar tenant={tenant} sub="all" onSub={() => {}} page={page} onNavigate={onNavigate} user={user} mobileOpen={mobileNavOpen} onMobileClose={() => setMobileNavOpen(false)} />
      <div className="main">
        <MobileTopbar title="WhatsApp Flows" onMenu={() => setMobileNavOpen((v) => !v)} />
        <div className="content">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 }}>
          <h2 style={{ margin: 0, fontSize: 20, fontWeight: 600 }}>WhatsApp Flows</h2>
          <button className="btn p" onClick={() => setShowCreate(true)} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <IconPlus size={14} /> Nuevo Flow
          </button>
        </div>

        {showCreate && (
          <div style={{ background: 'var(--sf)', border: '1px solid var(--bd)', borderRadius: 10, padding: 16, marginBottom: 16, display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap' }}>
            <label style={{ flex: 1, minWidth: 200 }}>
              <span style={{ fontSize: 13, color: 'var(--mu)', display: 'block', marginBottom: 4 }}>Nombre</span>
              <input className="input" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Ej: Formulario de registro" autoFocus />
            </label>
            {channels.length > 1 && (
              <label style={{ minWidth: 160 }}>
                <span style={{ fontSize: 13, color: 'var(--mu)', display: 'block', marginBottom: 4 }}>Canal</span>
                <select className="input" value={newChannelId} onChange={(e) => setNewChannelId(e.target.value)}>
                  {channels.map((c) => <option key={c.id} value={c.id}>{c.display_name}</option>)}
                </select>
              </label>
            )}
            <button className="btn p" onClick={handleCreate} disabled={!newName.trim() || !newChannelId}>Crear</button>
            <button className="btn" onClick={() => setShowCreate(false)}>Cancelar</button>
            {channels.length === 0 && <span style={{ fontSize: 13, color: 'var(--bad)' }}>Configura un canal WhatsApp en Configuración primero.</span>}
          </div>
        )}

        {msg && (
          <div className={`banner ${msg.kind}`} style={{ marginBottom: 12, whiteSpace: 'pre-line' }}>
            {msg.text}
            <button onClick={() => setMsg(null)} style={{ marginLeft: 12, background: 'none', border: 'none', cursor: 'pointer', fontWeight: 700, color: 'inherit', fontSize: 14 }}>×</button>
          </div>
        )}

        {loading ? (
          <p className="hint">Cargando...</p>
        ) : flows.length === 0 ? (
          <p className="hint">No hay flows creados. Crea uno para empezar.</p>
        ) : (
          <div style={{ display: 'grid', gap: 10 }}>
            {flows.map((f) => (
              <div
                key={f.id}
                style={{ background: 'var(--sf)', border: '1px solid var(--bd)', borderRadius: 10, padding: '14px 18px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }}
                onClick={() => onEditFlow(f.id)}
              >
                <div>
                  <div style={{ fontWeight: 600, fontSize: 15 }}>{f.name}</div>
                  <div style={{ fontSize: 12, color: 'var(--mu)', marginTop: 2 }}>
                    <span style={{ color: statusColor[f.status] || 'var(--mu)' }}>{statusLabel[f.status] || f.status}</span>
                    {f.meta_flow_id && <span> · Meta ID: {f.meta_flow_id}</span>}
                    <span> · {new Date(f.updated_at).toLocaleDateString('es')}</span>
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 6, alignItems: 'center' }} onClick={(e) => e.stopPropagation()}>
                  {f.status !== 'published' && (
                    <button className="btn p" onClick={(e) => handlePublish(e, f.id)} disabled={publishing === f.id} style={{ padding: '6px 12px', fontSize: 12 }}>
                      {publishing === f.id ? 'Publicando...' : 'Publicar'}
                    </button>
                  )}
                  <button className="btn" title="Eliminar" onClick={() => handleDelete(f.id)} style={{ padding: '6px 8px', color: 'var(--bad)' }}>
                    <IconTrash size={14} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
        </div>
      </div>
    </div>
  );
}

import { useState } from 'react';
import type { Page } from '../../app/App';
import { Sidebar } from '../../components/layout/Sidebar';
import { MobileTopbar } from '../../components/layout/MobileTopbar';
import { IconChevronRight } from '../../components/icons';
import { useAttributes, useConsents, useContactDetail, useContactNotes, useTimeline } from '../../hooks/useContactDetail';
import { usePipelineStages, useTags } from '../../hooks/useContacts';
import { api, ApiError, downloadFile } from '../../lib/api';
import { formatRelativeDay } from '../../lib/time';
import type { PipelineStage, TimelineFilter, Tenant, User } from '../../lib/types';

const CONSENT_CLS: Record<string, string> = { vigente: 'chip ok', pendiente: 'chip warn', sin_opt_in: 'chip' };
const CONSENT_LABEL: Record<string, string> = { vigente: 'Vigente', pendiente: 'Pendiente', sin_opt_in: 'Sin opt-in' };
const TIMELINE_TABS: { value: TimelineFilter; label: string }[] = [
  { value: 'all', label: 'Todo' },
  { value: 'conversations', label: 'Conversaciones' },
];

export function ContactDetailPage({
  ready,
  tenant,
  user,
  page,
  onNavigate,
  contactId,
  onBack,
  onOpenChat,
  onOpenConversation,
}: {
  ready: boolean;
  tenant: Tenant | null;
  user: User;
  page: Page;
  onNavigate: (page: Page) => void;
  contactId: string;
  onBack: () => void;
  onOpenChat: () => void;
  onOpenConversation: (conversationId: string) => void;
}) {
  const { contact, loading, loadError, refresh, update } = useContactDetail(ready, contactId);
  const { tags: allTags } = useTags(ready);
  const pipelineStages = usePipelineStages(ready);
  const { notes, add: addNote } = useContactNotes(ready, contactId);
  const { consents, add: addConsent } = useConsents(ready, contactId);
  const { definitions, values, setValue, createDefinition } = useAttributes(ready, contactId);
  const [timelineFilter, setTimelineFilter] = useState<TimelineFilter>('all');
  const { items: timeline, hasMore, loading: timelineLoading, loadMore } = useTimeline(ready, contactId, timelineFilter);
  const [editing, setEditing] = useState(false);
  const [noteDraft, setNoteDraft] = useState('');
  const [actionError, setActionError] = useState('');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const deleteContact = async () => {
    if (!confirm('Esto anonimiza los datos personales de este contacto y borra sus mensajes. No se puede deshacer. ¿Continuar?')) return;
    try {
      await api.delete(`/api/crm/contacts/${contactId}`);
      onBack();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'No se pudo eliminar el contacto');
    }
  };

  const exportData = async () => {
    try {
      await downloadFile(`/api/crm/contacts/${contactId}/data-export`, `contacto-${contactId}.json`);
    } catch {
      setActionError('No se pudo exportar los datos del contacto');
    }
  };

  return (
    <div className="app">
      <Sidebar tenant={tenant} sub="all" onSub={() => {}} page={page} onNavigate={onNavigate} user={user} mobileOpen={mobileNavOpen} onMobileClose={() => setMobileNavOpen(false)} />
      <div className="main">
        <MobileTopbar title="Contacto" onMenu={() => setMobileNavOpen(true)} />
        <div className="content">
          <button type="button" className="btn g sm" style={{ alignSelf: 'flex-start' }} onClick={onBack}>
            ← Volver a Contactos
          </button>

          {loadError && <div className="banner bad">{loadError}</div>}
          {actionError && <div className="banner bad">{actionError}</div>}

          {loading && !contact && <div className="skel" style={{ height: 80 }} />}

          {contact && (
            <>
              <div className="ph">
                <div className="row" style={{ gap: 14 }}>
                  <span className="av lg">{contact.name.slice(0, 2).toUpperCase()}</span>
                  <div>
                    <div className="row" style={{ gap: 8 }}>
                      <h1 className="t1" style={{ fontSize: 20 }}>
                        {contact.name}
                      </h1>
                      <span className={CONSENT_CLS[contact.consent_status]}>{CONSENT_LABEL[contact.consent_status]}</span>
                      <select
                        className="inp sm"
                        style={{ width: 150 }}
                        aria-label="Etapa del embudo de ventas"
                        value={contact.pipeline_stage}
                        onChange={(e) => update({ pipeline_stage: e.target.value as PipelineStage })}
                      >
                        {pipelineStages.map((s) => (
                          <option key={s.value} value={s.value}>
                            {s.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    <p className="sub">
                      {contact.phone_e164 || 'Sin teléfono'} · {contact.city || 'Sin ciudad'} · Cliente desde{' '}
                      {contact.customer_since ? formatRelativeDay(contact.customer_since) : '—'}
                    </p>
                  </div>
                </div>
                <div className="row" style={{ gap: 8 }}>
                  <button type="button" className="btn" onClick={() => setEditing((v) => !v)}>
                    {editing ? 'Listo' : 'Editar'}
                  </button>
                  <button type="button" className="btn p" onClick={onOpenChat}>
                    Abrir chat
                  </button>
                </div>
              </div>

              <div className="contactLayout">
                {/* Columna principal: línea de tiempo */}
                <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0, overflow: 'hidden' }}>
                  <div className="tabs" role="tablist" aria-label="Filtro de la línea de tiempo">
                    {TIMELINE_TABS.map((t) => (
                      <button key={t.value} type="button" className="tab" role="tab" aria-selected={timelineFilter === t.value} onClick={() => setTimelineFilter(t.value)}>
                        {t.label}
                      </button>
                    ))}
                  </div>

                  {timelineLoading && timeline.length === 0 && <div className="skel" style={{ height: 60 }} />}
                  {!timelineLoading && timeline.length === 0 && <p className="hint">Sin actividad todavía.</p>}

                  <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    {timeline.map((e, i) => (
                      <div key={i} className="row" style={{ gap: 10, alignItems: 'flex-start', borderBottom: '1px solid var(--bd)', paddingBottom: 10 }}>
                        <span className={`chip ${e.type === 'note' ? 'warn' : ''}`} style={{ flex: 'none' }}>
                          {e.type === 'note' ? 'Nota' : 'Conversación'}
                        </span>
                        <div className="sp">
                          <div style={{ fontWeight: 500 }}>
                            {e.title}
                            {e.message_count != null && <span className="hint"> · {e.message_count} mensajes</span>}
                          </div>
                          <div className="hint">{e.summary}</div>
                        </div>
                        <span className="hint num">{formatRelativeDay(e.occurred_at)}</span>
                        {e.type === 'conversation' && e.link && (
                          <button type="button" className="btn sm g" onClick={() => onOpenConversation(e.link!.split('/').pop()!)}>
                            Ir a la conversación
                          </button>
                        )}
                      </div>
                    ))}
                  </div>

                  {hasMore && (
                    <button type="button" className="btn sm" onClick={loadMore}>
                      Cargar más
                    </button>
                  )}
                </div>

                {/* Columna lateral */}
                <div className="contactSide">
                  <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <b className="t2">Datos</b>
                    {editing ? (
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                        <label className="fld">
                          <span className="lbl">Tipo de documento</span>
                          <select className="inp" value={contact.document_type || ''} onChange={(e) => update({ document_type: e.target.value })}>
                            <option value="">—</option>
                            <option value="DNI">DNI</option>
                            <option value="RUC">RUC</option>
                            <option value="CE">CE</option>
                          </select>
                        </label>
                        <DataField label="Número" value={contact.document_number || ''} editing onSave={(v) => update({ document_number: v })} />
                      </div>
                    ) : (
                      <div className="hint row" style={{ justifyContent: 'space-between', gap: 8 }}>
                        <span>Documento</span>
                        <span style={{ color: 'var(--tx)' }}>{contact.document_type ? `${contact.document_type} ${contact.document_number || ''}` : '—'}</span>
                      </div>
                    )}
                    <DataField label="Correo" value={contact.email || ''} editing={editing} onSave={(v) => update({ email: v })} />
                    <DataField label="Dirección" value={contact.address || ''} editing={editing} onSave={(v) => update({ address: v })} />
                    <DataField label="Ciudad" value={contact.city || ''} editing={editing} onSave={(v) => update({ city: v })} />
                    {definitions.map((def) => {
                      const current = values.find((v) => v.definition_id === def.id);
                      return <DataField key={def.id} label={def.name} value={current?.value || ''} editing={editing} onSave={(v) => setValue(def.id, v)} />;
                    })}
                    {editing && <NewAttributeField onCreate={createDefinition} />}
                  </div>

                  <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <b className="t2">Etiquetas</b>
                    <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                      {contact.tags.map((t) => (
                        <span key={t.id} className="chip pr">
                          {t.name}
                        </span>
                      ))}
                    </div>
                    <select
                      className="inp sm"
                      defaultValue=""
                      onChange={async (e) => {
                        if (!e.target.value) return;
                        await api.post(`/api/crm/contacts/${contactId}/tags/${e.target.value}`);
                        e.target.value = '';
                        refresh();
                      }}
                      aria-label="Agregar etiqueta"
                    >
                      <option value="" disabled>
                        + Etiqueta
                      </option>
                      {allTags.filter((t) => !contact.tags.some((ct) => ct.id === t.id)).map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <b className="t2">Notas internas</b>
                    {notes.map((n) => (
                      <div key={n.id} className="hint" style={{ borderBottom: '1px solid var(--bd)', paddingBottom: 8 }}>
                        {n.body}
                        <div style={{ marginTop: 2 }}>{formatRelativeDay(n.created_at)}</div>
                      </div>
                    ))}
                    <textarea className="inp" rows={2} placeholder="Escribe una nota…" value={noteDraft} onChange={(e) => setNoteDraft(e.target.value)} />
                    <button
                      type="button"
                      className="btn sm"
                      disabled={!noteDraft.trim()}
                      onClick={async () => {
                        await addNote(noteDraft);
                        setNoteDraft('');
                      }}
                    >
                      Agregar nota
                    </button>
                  </div>

                  <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <b className="t2">Registro de consentimiento</b>
                    {consents.length === 0 && <p className="hint">Sin registros todavía.</p>}
                    {consents.map((c) => (
                      <div key={c.id} className="hint">
                        <b>{c.status === 'granted' ? 'Aceptó' : c.status === 'revoked' ? 'Revocó' : 'Pendiente'}</b> · {c.evidence}
                        <div>{formatRelativeDay(c.created_at)}</div>
                      </div>
                    ))}
                    <div className="row" style={{ gap: 6 }}>
                      <button type="button" className="btn sm" onClick={() => addConsent('granted', 'Confirmado manualmente en el CRM')}>
                        Marcar vigente
                      </button>
                      <button type="button" className="btn sm" onClick={() => addConsent('revoked', 'Revocado manualmente en el CRM')}>
                        Revocar
                      </button>
                    </div>
                  </div>

                  <div className="card pad" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <b className="t2">Derechos de datos</b>
                    <button type="button" className="btn sm" onClick={exportData}>
                      Exportar datos del contacto
                    </button>
                    <button type="button" className="btn sm d" onClick={deleteContact}>
                      Eliminar contacto
                    </button>
                  </div>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function DataField({ label, value, editing, onSave }: { label: string; value: string; editing: boolean; onSave: (value: string) => void }) {
  const [draft, setDraft] = useState(value);
  if (!editing) {
    return (
      <div className="hint row" style={{ justifyContent: 'space-between', gap: 8 }}>
        <span>{label}</span>
        <span style={{ color: 'var(--tx)' }}>{value || '—'}</span>
      </div>
    );
  }
  return (
    <label className="fld">
      <span className="lbl">{label}</span>
      <input className="inp" value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={() => draft !== value && onSave(draft)} />
    </label>
  );
}

function NewAttributeField({ onCreate }: { onCreate: (name: string) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  if (!open) {
    return (
      <button type="button" className="pbtn" style={{ padding: 0 }} onClick={() => setOpen(true)}>
        <span>Agregar atributo</span>
        <IconChevronRight size={14} />
      </button>
    );
  }
  return (
    <div className="row" style={{ gap: 6 }}>
      <input className="inp sm" placeholder="Nombre del atributo" value={name} onChange={(e) => setName(e.target.value)} />
      <button
        type="button"
        className="btn sm"
        onClick={() => {
          if (!name.trim()) return;
          onCreate(name.trim());
          setName('');
          setOpen(false);
        }}
      >
        Crear
      </button>
    </div>
  );
}

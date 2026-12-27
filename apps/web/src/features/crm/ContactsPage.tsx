import { useState } from 'react';
import type { Page } from '../../app/App';
import { Sidebar } from '../../components/layout/Sidebar';
import { MobileTopbar } from '../../components/layout/MobileTopbar';
import { useContacts, useTags } from '../../hooks/useContacts';
import { useSegments } from '../../hooks/useSegments';
import { api, downloadFile } from '../../lib/api';
import type { ContactFilters, ContactListItem, PipelineStage, Tenant, User } from '../../lib/types';
import { BulkActionBar } from './BulkActionBar';
import { ContactFilterBar } from './ContactFilterBar';
import { ContactsTable } from './ContactsTable';
import { DuplicatesModal } from './DuplicatesModal';
import { NewContactModal } from './NewContactModal';
import { openContactChat } from './openContactChat';

export function ContactsPage({
  ready,
  tenant,
  user,
  page,
  onNavigate,
  onOpenDetail,
}: {
  ready: boolean;
  tenant: Tenant | null;
  user: User;
  page: Page;
  onNavigate: (page: Page) => void;
  onOpenDetail: (contactId: string) => void;
}) {
  const [filters, setFilters] = useState<ContactFilters>({});
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [showNewContact, setShowNewContact] = useState(false);
  const [showDuplicates, setShowDuplicates] = useState(false);
  const [tab, setTab] = useState<'contacts' | 'segments'>('contacts');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const { items, total, hasNext, hasPrev, page: pageNum, loading, loadError, nextPage, prevPage, refresh } = useContacts(ready, filters);
  const { tags, refresh: refreshTags } = useTags(ready);
  const { segments, save: saveSegment, remove: removeSegment } = useSegments(ready);


  const toggleSelect = (id: string) => {
    setSelected((current) => {
      const next = new Set(current);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };

  const toggleSelectAll = () => {
    setSelected((current) => (items.every((c) => current.has(c.id)) ? new Set() : new Set(items.map((c) => c.id))));
  };

  const openChat = (contact: ContactListItem) => { void openContactChat(contact.id); };

  const changeStage = async (contact: ContactListItem, stage: PipelineStage) => {
    await api.patch(`/api/crm/contacts/${contact.id}`, { pipeline_stage: stage });
    refresh();
  };

  const [exportError, setExportError] = useState('');
  const exportCsv = async () => {
    setExportError('');
    const params = new URLSearchParams();
    if (filters.q) params.set('q', filters.q);
    if (filters.tag_id) params.set('tag_id', filters.tag_id);
    if (filters.channel) params.set('channel', filters.channel);
    try {
      await downloadFile(`/api/crm/contacts/export?${params.toString()}`, 'contactos.csv');
    } catch {
      setExportError('No se pudo exportar (requiere rol admin u owner).');
    }
  };

  return (
    <div className="app">
      <Sidebar tenant={tenant} sub="all" onSub={() => {}} page={page} onNavigate={onNavigate} user={user} mobileOpen={mobileNavOpen} onMobileClose={() => setMobileNavOpen(false)} />
      <div className="main">
        <MobileTopbar title="CRM" onMenu={() => setMobileNavOpen(true)} />
        <div className="content">
          <div className="ph">
            <div>
              <h1 className="t1">Contactos</h1>
              <p className="sub">{total} contactos</p>
            </div>
            <div className="row" style={{ gap: 8 }}>
              <button type="button" className="btn" disabled title="Importar CSV (próximamente)">
                Importar
              </button>
              <button type="button" className="btn" onClick={exportCsv}>
                Exportar
              </button>
              <button type="button" className="btn" onClick={() => setShowDuplicates(true)}>
                Duplicados
              </button>
              <button type="button" className="btn p" onClick={() => setShowNewContact(true)}>
                + Nuevo contacto
              </button>
            </div>
          </div>

          <div className="tabs" role="tablist" aria-label="Vistas de contactos">
            <button type="button" className="tab" role="tab" aria-selected={tab === 'contacts'} onClick={() => setTab('contacts')}>
              Contactos
            </button>
            <button type="button" className="tab" role="tab" aria-selected={tab === 'segments'} onClick={() => setTab('segments')}>
              Segmentos guardados {segments.length > 0 && `(${segments.length})`}
            </button>
          </div>

          {exportError && <div className="banner bad">{exportError}</div>}

          {tab === 'segments' ? (
            <div className="scrollArea">
              <div className="tw">
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>Segmento</th>
                      <th>Contactos</th>
                      <th>Compartido</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {segments.map((s) => (
                      <tr key={s.id}>
                        <td>{s.name}</td>
                        <td className="num">{s.count}</td>
                        <td>{s.shared ? 'Sí' : 'No'}</td>
                        <td>
                          <div className="ra">
                            <button
                              type="button"
                              className="btn sm g"
                              onClick={() => {
                                setFilters(s.filter);
                                setTab('contacts');
                              }}
                            >
                              Aplicar
                            </button>
                            <button type="button" className="btn sm d" onClick={() => removeSegment(s.id)}>
                              Eliminar
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                    {segments.length === 0 && (
                      <tr>
                        <td colSpan={4} className="hint">
                          Aún no guardaste ningún segmento. Aplica filtros en "Contactos" y usa "Guardar segmento".
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <>
              <ContactFilterBar filters={filters} onChange={setFilters} tags={tags} onSaveSegment={(name) => saveSegment(name, filters, false)} />

              {selected.size > 0 && (
                <BulkActionBar
                  selectedIds={[...selected]}
                  tags={tags}
                  onClear={() => setSelected(new Set())}
                  onDone={() => {
                    setSelected(new Set());
                    refresh();
                    refreshTags();
                  }}
                />
              )}

              <div className="scrollArea">
              {loadError ? (
                <div className="banner bad">{loadError}</div>
              ) : (
                <>
                  <ContactsTable
                    items={items}
                    loading={loading}
                    selected={selected}
                    onToggleSelect={toggleSelect}
                    onToggleSelectAll={toggleSelectAll}
                    onOpenChat={openChat}
                    onOpenDetail={(c) => onOpenDetail(c.id)}
                    onChangeStage={changeStage}
                  />

                  {items.length > 0 && (
                    <div className="row" style={{ justifyContent: 'space-between' }}>
                      <span className="hint">
                        Mostrando página {pageNum} · {items.length} de {total}
                      </span>
                      <div className="row" style={{ gap: 8 }}>
                        <button type="button" className="btn sm" disabled={!hasPrev} onClick={prevPage}>
                          Anterior
                        </button>
                        <button type="button" className="btn sm" disabled={!hasNext} onClick={nextPage}>
                          Siguiente
                        </button>
                      </div>
                    </div>
                  )}
                </>
              )}
              </div>
            </>
          )}
        </div>
      </div>

      {showNewContact && (
        <NewContactModal
          onClose={() => setShowNewContact(false)}
          onCreated={() => {
            setShowNewContact(false);
            refresh();
          }}
        />
      )}

      {showDuplicates && (
        <DuplicatesModal
          ready={ready}
          onClose={() => setShowDuplicates(false)}
          onMerged={() => {
            refresh();
          }}
        />
      )}
    </div>
  );
}

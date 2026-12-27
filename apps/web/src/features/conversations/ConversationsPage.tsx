import { useEffect, useRef, useState } from 'react';
import type { Page } from '../../app/App';
import { Sidebar } from '../../components/layout/Sidebar';
import { MobileTopbar } from '../../components/layout/MobileTopbar';
import { useConversations } from '../../hooks/useConversations';
import { api } from '../../lib/api';
import { navigate, useRoute } from '../../lib/route';
import { ChatPanel } from './ChatPanel';
import { ConversationList } from './ConversationList';
import type { ChannelFilter, ChannelPublic, Conversation, ConversationStatusFilter, Tenant, User } from '../../lib/types';

export function ConversationsPage({
  ready,
  tenant,
  user,
  page,
  onNavigate,
}: {
  ready: boolean;
  tenant: Tenant | null;
  user: User;
  page: Page;
  onNavigate: (page: Page) => void;
}) {
  const [sub, setSub] = useState<ConversationStatusFilter>('all');
  const [channel, setChannel] = useState<ChannelFilter>('all');
  const [selected, setSelected] = useState<Conversation | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  /** En móvil solo se muestra una de las dos columnas: la lista o el chat.
   * Al tocar una conversación cambiamos a 'chat'; al tocar "← Volver"
   * en el header del chat volvemos a 'list'. En desktop (≥768px) ambas
   * columnas son visibles y mobileView se ignora vía CSS. */
  const [mobileView, setMobileView] = useState<'list' | 'chat'>('list');
  const [tenantChannels, setTenantChannels] = useState<ChannelPublic[]>([]);
  const { conversations, loadError, refresh } = useConversations(ready, sub, channel, user.id);

  useEffect(() => {
    if (!ready) return;
    api.get<ChannelPublic[]>('/api/settings/channels').then(setTenantChannels).catch(() => {});
  }, [ready]);

  // The open conversation lives in the URL (#/conversations/<id>) so a reload
  // or "Ir a la conversación" from the CRM lands on the same chat.
  const routeConversationId = useRoute()[1] ?? null;
  // Si el chat pedido desde el CRM está cerrado no sale en "Todas": se prueba
  // una vez con el filtro "Cerradas".
  const triedClosedFor = useRef<string | null>(null);

  useEffect(() => {
    if (!routeConversationId) {
      setSelected(null);
      return;
    }
    if (selected?.id === routeConversationId) return;
    const match = conversations.find((c) => c.id === routeConversationId);
    if (match) {
      setSelected(match);
      setMobileView('chat');
    } else if (conversations.length > 0 && sub !== 'closed' && triedClosedFor.current !== routeConversationId) {
      triedClosedFor.current = routeConversationId;
      api.get<Conversation[]>('/api/conversations?status=closed').then((closed) => {
        if (closed.some((c) => c.id === routeConversationId)) setSub('closed');
      }).catch(() => {});
    }
  }, [routeConversationId, conversations, selected?.id, sub]);

  const select = (conversation: Conversation) => {
    setSelected(conversation);
    setMobileView('chat');
    navigate(['conversations', conversation.id], { replace: true });
  };

  const patchSelected = (updated: Conversation) => {
    if ((updated.status === 'closed' && sub !== 'closed') || (updated.status === 'open' && sub === 'closed')) {
      setSelected(null);
      navigate(['conversations'], { replace: true });
    } else {
      setSelected(updated);
    }
    refresh();
  };

  return (
    <div className="app">
      <Sidebar
        tenant={tenant}
        sub={sub}
        onSub={setSub}
        page={page}
        onNavigate={onNavigate}
        user={user}
        mobileOpen={mobileNavOpen}
        onMobileClose={() => setMobileNavOpen(false)}
      />
      <div className="main">
        <MobileTopbar title="Conversaciones" onMenu={() => setMobileNavOpen(true)} />
        {loadError ? (
          <div className="banner bad" style={{ margin: 16 }}>
            {loadError}
          </div>
        ) : (
          <div className={`convSplit convSplit--${mobileView}`} style={{ flex: 1, minHeight: 0, display: 'flex', borderTop: '1px solid var(--bd)' }}>
            <ConversationList ready={ready} conversations={conversations} selectedId={selected?.id ?? null} onSelect={select} channel={channel} onChannel={setChannel} userRole={user.role} tenantChannels={tenantChannels} />
            <ChatPanel conversation={selected} ready={ready} onPatched={patchSelected} user={user} tenant={tenant} onBack={() => setMobileView('list')} />
          </div>
        )}
      </div>
    </div>
  );
}

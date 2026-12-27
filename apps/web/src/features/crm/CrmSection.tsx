import type { Page } from '../../app/App';
import type { Tenant, User } from '../../lib/types';
import { ContactDetailPage } from './ContactDetailPage';
import { ContactsPage } from './ContactsPage';
import { navigate, useRoute } from '../../lib/route';
import { openContactChat } from './openContactChat';

export function CrmSection({
  ready,
  tenant,
  user,
  page,
  onNavigate,
  onOpenConversation,
}: {
  ready: boolean;
  tenant: Tenant | null;
  user: User;
  page: Page;
  onNavigate: (page: Page) => void;
  onOpenConversation: (conversationId: string) => void;
}) {
  const selectedContactId = useRoute()[1] ?? null;
  const setSelectedContactId = (id: string | null) => navigate(['crm', id]);

  if (selectedContactId) {
    return (
      <ContactDetailPage
        ready={ready}
        tenant={tenant}
        user={user}
        page={page}
        onNavigate={onNavigate}
        contactId={selectedContactId}
        onBack={() => setSelectedContactId(null)}
        onOpenChat={() => { void openContactChat(selectedContactId); }}
        onOpenConversation={onOpenConversation}
      />
    );
  }

  return <ContactsPage ready={ready} tenant={tenant} user={user} page={page} onNavigate={onNavigate} onOpenDetail={setSelectedContactId} />;
}

import type { Page } from '../../app/App';
import { navigate, useRoute } from '../../lib/route';
import type { Tenant, User, WhatsAppFlowDetail } from '../../lib/types';
import { FlowListPage } from './FlowListPage';
import { FlowEditorPage } from './FlowEditorPage';

export function FlowsSection({ ready, tenant, user, page, onNavigate }: {
  ready: boolean;
  tenant: Tenant | null;
  user: User;
  page: Page;
  onNavigate: (page: Page) => void;
}) {
  const editingFlowId = useRoute()[1] ?? null;
  const setEditingFlowId = (id: string | null) => navigate(['flows', id]);

  if (editingFlowId) {
    return <FlowEditorPage flowId={editingFlowId} user={user} onBack={() => setEditingFlowId(null)} />;
  }

  return (
    <FlowListPage
      ready={ready}
      tenant={tenant}
      user={user}
      page={page}
      onNavigate={onNavigate}
      onEditFlow={setEditingFlowId}
    />
  );
}

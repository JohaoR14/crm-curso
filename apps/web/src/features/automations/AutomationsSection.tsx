import type { Page } from '../../app/App';
import { navigate, useRoute } from '../../lib/route';
import type { Tenant, User } from '../../lib/types';
import { AutomationListPage } from './AutomationListPage';
import { AutomationEditorPage } from './AutomationEditorPage';

export function AutomationsSection({ ready, tenant, user, page, onNavigate }: {
  ready: boolean;
  tenant: Tenant | null;
  user: User;
  page: Page;
  onNavigate: (page: Page) => void;
}) {
  const editingFlowId = useRoute()[1] ?? null;
  const setEditingFlowId = (id: string | null) => navigate(['automations', id]);

  if (editingFlowId) {
    return <AutomationEditorPage flowId={editingFlowId} user={user} onBack={() => setEditingFlowId(null)} />;
  }

  return (
    <AutomationListPage
      ready={ready}
      tenant={tenant}
      user={user}
      page={page}
      onNavigate={onNavigate}
      onEditFlow={setEditingFlowId}
    />
  );
}

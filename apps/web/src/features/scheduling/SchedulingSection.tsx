import type { Page } from '../../app/App';
import type { Tenant, User } from '../../lib/types';
import { SchedulingPage } from './SchedulingPage';

export function SchedulingSection({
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
  return <SchedulingPage ready={ready} tenant={tenant} user={user} page={page} onNavigate={onNavigate} />;
}

import { CrmSection } from '../features/crm/CrmSection';
import { ConversationsPage } from '../features/conversations/ConversationsPage';
import { LoginPage } from '../features/auth/LoginPage';
import { SetupPage } from '../features/auth/SetupPage';
import { SettingsPage } from '../features/settings/SettingsPage';
import { ReportsPage } from '../features/reports/ReportsPage';
import { FlowsSection } from '../features/flows/FlowsSection';
import { AutomationsSection } from '../features/automations/AutomationsSection';
import { SchedulingSection } from '../features/scheduling/SchedulingSection';
import { TemplatesPage } from '../features/templates/TemplatesPage';
import { useAuth } from '../hooks/useAuth';
import { can } from '../lib/permissions';
import { navigate, useRoute } from '../lib/route';

export type Page = 'conversations' | 'crm' | 'scheduling' | 'settings' | 'reports' | 'flows' | 'automations' | 'templates';

const PAGES: Page[] = ['conversations', 'crm', 'scheduling', 'settings', 'reports', 'flows', 'automations', 'templates'];

export function App() {
  const { user, ready, needsSetup, login, setup } = useAuth();
  const route = useRoute();
  const page: Page = PAGES.includes(route[0] as Page) ? (route[0] as Page) : 'conversations';
  const setPage = (p: Page) => navigate([p]);
  const tenant = user?.tenant ?? null;
  const openConversation = (conversationId: string) => navigate(['conversations', conversationId]);

  if (!ready) {
    return null;
  }

  if (!user) {
    if (needsSetup) return <SetupPage onSetup={setup} />;
    return <LoginPage onLogin={login} />;
  }

  if (page === 'settings' && can(user, 'settings', 'view')) {
    return <SettingsPage ready={ready} tenant={tenant} user={user} page={page} onNavigate={setPage} />;
  }
  if (page === 'crm' && can(user, 'crm', 'view')) {
    return <CrmSection ready={ready} tenant={tenant} user={user} page={page} onNavigate={setPage} onOpenConversation={openConversation} />;
  }
  if (page === 'scheduling' && can(user, 'scheduling', 'view')) {
    return <SchedulingSection ready={ready} tenant={tenant} user={user} page={page} onNavigate={setPage} />;
  }
  if (page === 'reports' && (user.role === 'owner' || user.role === 'admin')) {
    return <ReportsPage ready={ready} tenant={tenant} user={user} page={page} onNavigate={setPage} />;
  }
  if (page === 'flows' && can(user, 'automations', 'view')) {
    return <FlowsSection ready={ready} tenant={tenant} user={user} page={page} onNavigate={setPage} />;
  }
  if (page === 'templates' && can(user, 'conversations', 'view')) {
    return <TemplatesPage ready={ready} tenant={tenant} user={user} page={page} onNavigate={setPage} />;
  }
  if (page === 'automations' && can(user, 'automations', 'view')) {
    return <AutomationsSection ready={ready} tenant={tenant} user={user} page={page} onNavigate={setPage} />;
  }
  return (
    <ConversationsPage
      ready={ready}
      tenant={tenant}
      user={user}
      page={page}
      onNavigate={setPage}
    />
  );
}

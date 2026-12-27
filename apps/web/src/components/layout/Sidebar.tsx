import { useState } from 'react';
import type { Page } from '../../app/App';
import { IconAutomation, IconCalendar, IconChart, IconConversations, IconCrm, IconFlow, IconLogout, IconMoon, IconSettings, IconSidebar, IconSun, IconCopy } from '../icons';
import { clearToken } from '../../lib/api';
import { can } from '../../lib/permissions';
import { useTheme } from '../../lib/useTheme';
import type { ConversationStatusFilter, Tenant, User } from '../../lib/types';

function getSubTabs(user: User): { value: ConversationStatusFilter; label: string }[] {
  const level = user.role;
  return [
    { value: 'all', label: level === 'agent' ? 'Mis conversaciones' : 'Todas' },
    { value: 'sales', label: 'Ventas' },
    { value: 'unattended', label: 'No atendidas' },
    { value: 'closed', label: 'Cerradas' },
  ];
}

const COLLAPSE_KEY = 'sidebar_collapsed';

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSE_KEY) === '1';
  } catch {
    return false;
  }
}

export function Sidebar({
  tenant,
  sub,
  onSub,
  page,
  onNavigate,
  user,
  mobileOpen = false,
  onMobileClose,
}: {
  tenant: Tenant | null;
  sub: ConversationStatusFilter;
  onSub: (value: ConversationStatusFilter) => void;
  page: Page;
  onNavigate: (page: Page) => void;
  user: User;
  /** En móvil (<768px) el sidebar vive como drawer oculto. Esta prop lo
   * muestra/oculta. En desktop se ignora (el sidebar siempre es visible). */
  mobileOpen?: boolean;
  onMobileClose?: () => void;
}) {
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const { theme, toggle: toggleTheme } = useTheme();
  const initial = tenant?.name.trim().charAt(0).toUpperCase() || 'C';
  /** En móvil (drawer) siempre queremos ver los nombres, aunque el estado
   * `collapsed` haya quedado guardado como true de una sesión desktop. */
  const showLabels = !collapsed || mobileOpen;

  /** Al navegar en móvil cerramos el drawer automáticamente para que el
   * usuario vea el contenido que acaba de pedir. */
  const handleNavigate = (p: Page) => {
    onNavigate(p);
    onMobileClose?.();
  };

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(COLLAPSE_KEY, next ? '1' : '0');
      } catch {
        /* ignora — localStorage bloqueado no debe romper el toggle */
      }
      return next;
    });
  };

  const canCrm = can(user, 'crm', 'view');
  const canScheduling = can(user, 'scheduling', 'view');
  const canSettings = can(user, 'settings', 'view');
  const canAutomations = can(user, 'automations', 'view');

  const navClasses = ['side'];
  if (collapsed) navClasses.push('collapsed');
  if (mobileOpen) navClasses.push('mobileOpen');

  return (
    <>
      {mobileOpen && <div className="scrim mobileNavScrim" onClick={onMobileClose} />}
      <nav className={navClasses.join(' ')} aria-label="Principal">
      <div className="sideHead">
        {tenant?.logo_url ? (
          <img src={tenant.logo_url} alt="" className="sidelogo" />
        ) : (
          <div className="sidelogo" style={{ background: 'var(--pr)', color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 16, fontWeight: 700 }}>{initial}</div>
        )}
        {showLabels && <b className="sideBrand">{tenant?.name || 'CRM'}</b>}
        <button
          type="button"
          className="sideToggle"
          aria-label={collapsed ? 'Expandir barra lateral' : 'Colapsar barra lateral'}
          onClick={(e) => {
            toggleCollapsed();
            // Sin esto el botón conserva el foco tras el click, y el CSS
            // :focus-visible lo mantendría visible sobre el logo aunque el
            // mouse ya no esté encima (se vería el toggle siempre).
            e.currentTarget.blur();
          }}
        >
          <IconSidebar size={16} />
        </button>
      </div>

      {canCrm && (
        <button type="button" className="nav" aria-current={page === 'crm' ? 'page' : 'false'} title={collapsed ? 'CRM' : undefined} onClick={() => handleNavigate('crm')}>
          <IconCrm />
          {showLabels && <span className="sp">CRM</span>}
        </button>
      )}
      <button type="button" className="nav" aria-current={page === 'conversations' ? 'page' : 'false'} title={collapsed ? 'Conversaciones' : undefined} onClick={() => handleNavigate('conversations')}>
        <IconConversations />
        {showLabels && <span className="sp">Conversaciones</span>}
      </button>

      {showLabels &&
        page === 'conversations' &&
        getSubTabs(user).map((tab) => (
          <button key={tab.value} type="button" className="snav" aria-current={sub === tab.value ? 'page' : 'false'} onClick={() => onSub(tab.value)}>
            {tab.label}
          </button>
        ))}

      {canAutomations && (
        <>
        <button type="button" className="nav" aria-current={page === 'flows' ? 'page' : 'false'} title={collapsed ? 'Flows' : undefined} onClick={() => handleNavigate('flows')}>
          <IconFlow />
          {showLabels && <span className="sp">Flows</span>}
        </button>
        <button type="button" className="nav" aria-current={page === 'automations' ? 'page' : 'false'} title={collapsed ? 'Automatizaciones' : undefined} onClick={() => handleNavigate('automations')}>
          <IconAutomation />
          {showLabels && <span className="sp">Automatizaciones</span>}
        </button>
        </>
      )}

      {canScheduling && (
        <button type="button" className="nav" aria-current={page === 'scheduling' ? 'page' : 'false'} title={collapsed ? 'Agenda' : undefined} onClick={() => handleNavigate('scheduling')}>
          <IconCalendar />
          {showLabels && <span className="sp">Agenda</span>}
        </button>
      )}

      {can(user, 'conversations', 'view') && (
        <button type="button" className="nav" aria-current={page === 'templates' ? 'page' : 'false'} title={collapsed ? 'Plantillas' : undefined} onClick={() => handleNavigate('templates')}>
          <IconCopy />
          {showLabels && <span className="sp">Plantillas</span>}
        </button>
      )}

      {(user.role === 'owner' || user.role === 'admin') && (
        <button type="button" className="nav" aria-current={page === 'reports' ? 'page' : 'false'} title={collapsed ? 'Reportes' : undefined} onClick={() => handleNavigate('reports')}>
          <IconChart />
          {showLabels && <span className="sp">Reportes</span>}
        </button>
      )}

      <div className="sp" />
      {canSettings && (
        <button type="button" className="nav" aria-current={page === 'settings' ? 'page' : 'false'} title={collapsed ? 'Configuración' : undefined} onClick={() => handleNavigate('settings')}>
          <IconSettings />
          {showLabels && <span className="sp">Configuración</span>}
        </button>
      )}
      <button
        type="button"
        className="nav"
        title={collapsed ? (theme === 'dark' ? 'Modo claro' : 'Modo oscuro') : undefined}
        onClick={toggleTheme}
      >
        {theme === 'dark' ? <IconSun /> : <IconMoon />}
        {showLabels && <span className="sp">{theme === 'dark' ? 'Modo claro' : 'Modo oscuro'}</span>}
      </button>
      <button
        type="button"
        className="nav"
        title={collapsed ? 'Cerrar sesión' : undefined}
        onClick={() => {
          clearToken();
          window.location.reload();
        }}
      >
        <IconLogout />
        {showLabels && <span className="sp">Cerrar sesión</span>}
      </button>
      </nav>
    </>
  );
}

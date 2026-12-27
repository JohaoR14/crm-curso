import { IconMenu } from '../icons';

/** Barra superior visible solo en pantallas <768px (ver `.mobileTopbar` en
 * components.css). Muestra un botón hamburguesa para abrir el drawer del
 * Sidebar y el título de la sección actual. En desktop queda oculta y el
 * Sidebar se renderiza como flex-item normal. */
export function MobileTopbar({ title, onMenu }: { title: string; onMenu: () => void }) {
  return (
    <div className="mobileTopbar">
      <button type="button" className="btn g ic" aria-label="Abrir menú" onClick={onMenu}>
        <IconMenu size={18} />
      </button>
      <b className="mobileTopbarTitle">{title}</b>
    </div>
  );
}

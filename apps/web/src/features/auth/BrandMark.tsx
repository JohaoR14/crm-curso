/** Logo de texto neutro (sin imagen) para las pantallas de acceso. */
export function BrandMark() {
  return (
    <div
      aria-hidden="true"
      style={{
        width: 64, height: 64, borderRadius: 16, background: 'var(--pr)', color: 'var(--prt)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 20, fontWeight: 800, letterSpacing: 0.5,
      }}
    >
      CRM
    </div>
  );
}

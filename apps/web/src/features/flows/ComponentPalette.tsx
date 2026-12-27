import { COMPONENT_CATALOG, CATEGORY_LABELS, CATEGORY_ORDER, type CatalogEntry } from './flow-types';

export function ComponentPalette({ onAdd }: {
  onAdd: (comp: Record<string, unknown>) => void;
}) {
  const byCategory: Record<string, CatalogEntry[]> = {};
  for (const entry of COMPONENT_CATALOG) {
    if (!byCategory[entry.category]) byCategory[entry.category] = [];
    byCategory[entry.category].push(entry);
  }

  return (
    <div>
      <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 10 }}>Componentes</div>
      {CATEGORY_ORDER.map((cat) => {
        const items = byCategory[cat];
        if (!items?.length) return null;
        return (
          <div key={cat} style={{ marginBottom: 14 }}>
            <div style={{ fontSize: 10, color: 'var(--fg2)', textTransform: 'uppercase', letterSpacing: 0.8, marginBottom: 4, fontWeight: 600 }}>
              {CATEGORY_LABELS[cat] || cat}
            </div>
            {items.map((entry) => (
              <button
                key={entry.type}
                className="btn"
                onClick={() => onAdd(entry.defaults())}
                title={entry.description}
                style={{
                  width: '100%',
                  textAlign: 'left',
                  padding: '5px 8px',
                  marginBottom: 2,
                  fontSize: 12,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 6,
                  borderRadius: 6,
                }}
              >
                <span style={{ fontSize: 14, width: 20, textAlign: 'center' }}>{entry.icon}</span>
                {entry.label}
              </button>
            ))}
          </div>
        );
      })}
    </div>
  );
}

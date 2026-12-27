type FlowScreen = {
  id: string;
  title: string;
  terminal?: boolean;
  data?: Record<string, any>;
  layout: { type: string; children: any[] };
};

type Props = {
  screen: FlowScreen | null;
  allScreens?: FlowScreen[];
  onNavigate?: (screenId: string) => void;
};

const GREEN = '#075E54';
const GREEN_LIGHT = '#25D366';
const INPUT_BG = '#F5F6F8';
const INPUT_BORDER = '#E0E2E6';
const LABEL_COLOR = '#667085';
const FONT = "-apple-system, system-ui, 'Segoe UI', sans-serif";

export function PhonePreview({ screen, allScreens, onNavigate }: Props) {
  if (!screen) return null;

  const children = screen.layout?.children || [];
  const hasFooter = flattenComponents(children).some((c: any) => c.type === 'Footer');

  return (
    <div style={{
      width: 290,
      minHeight: 520,
      maxHeight: 620,
      borderRadius: 36,
      background: '#fff',
      boxShadow: '0 8px 32px rgba(0,0,0,0.12), 0 2px 8px rgba(0,0,0,0.06)',
      overflow: 'hidden',
      display: 'flex',
      flexDirection: 'column',
      fontFamily: FONT,
      color: '#1B1B1B',
      fontSize: 14,
      position: 'relative',
      border: '2px solid #E0E0E0',
    }}>
      {/* Notch */}
      <div style={{ height: 24, background: '#000', display: 'flex', alignItems: 'center', justifyContent: 'center', position: 'relative' }}>
        <div style={{ width: 80, height: 6, background: '#1a1a1a', borderRadius: 3 }} />
        <div style={{ position: 'absolute', right: 12, top: 6, width: 8, height: 8, background: '#333', borderRadius: '50%' }} />
      </div>

      {/* Header */}
      <div style={{ background: GREEN, padding: '10px 12px', display: 'flex', alignItems: 'center', gap: 8 }}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
          <polyline points="15 18 9 12 15 6" />
        </svg>
        <span style={{ color: '#fff', fontSize: 15, fontWeight: 600, flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {screen.title || screen.id}
        </span>
      </div>

      {/* Body */}
      <div style={{
        flex: 1,
        padding: '14px 16px',
        overflowY: 'auto',
        display: 'flex',
        flexDirection: 'column',
        gap: 0,
      }}>
        <ComponentList components={children} onNavigate={onNavigate} />
        {!hasFooter && children.length === 0 && (
          <div style={{ color: '#aaa', fontSize: 13, textAlign: 'center', padding: 40 }}>
            Pantalla vacía
          </div>
        )}
      </div>
    </div>
  );
}

function flattenComponents(components: any[]): any[] {
  const result: any[] = [];
  for (const c of components) {
    result.push(c);
    if (c.type === 'Form' && Array.isArray(c.children)) {
      result.push(...flattenComponents(c.children));
    }
  }
  return result;
}

function ComponentList({ components, onNavigate }: { components: any[]; onNavigate?: (id: string) => void }) {
  const footerComp = components.find((c: any) => c.type === 'Footer');
  const nonFooter = components.filter((c: any) => c.type !== 'Footer');

  return (
    <>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12, flex: 1 }}>
        {nonFooter.map((comp: any, i: number) => (
          <PreviewComponent key={i} comp={comp} onNavigate={onNavigate} />
        ))}
      </div>
      {footerComp && (
        <div style={{ marginTop: 'auto', paddingTop: 14 }}>
          <PreviewComponent comp={footerComp} onNavigate={onNavigate} />
        </div>
      )}
    </>
  );
}

function PreviewComponent({ comp, onNavigate }: { comp: any; onNavigate?: (id: string) => void }) {
  const type = String(comp.type || '');

  switch (type) {
    case 'TextHeading':
      return <div style={{ fontWeight: 700, fontSize: 17, lineHeight: 1.3 }}>{comp.text || 'Título'}</div>;

    case 'TextSubheading':
      return <div style={{ fontWeight: 600, fontSize: 15, lineHeight: 1.3 }}>{comp.text || 'Subtítulo'}</div>;

    case 'TextBody': {
      const fw = comp['font-weight'];
      const style: React.CSSProperties = { fontSize: 14, lineHeight: 1.5, color: '#3C3C3C' };
      if (fw === 'bold' || fw === 'bold_italic') style.fontWeight = 700;
      if (fw === 'italic' || fw === 'bold_italic') style.fontStyle = 'italic';
      if (comp.strikethrough) style.textDecoration = 'line-through';
      return <div style={style}>{comp.text || 'Texto'}</div>;
    }

    case 'TextCaption': {
      const fw = comp['font-weight'];
      const style: React.CSSProperties = { fontSize: 12, lineHeight: 1.4, color: '#8A8A8A' };
      if (fw === 'bold' || fw === 'bold_italic') style.fontWeight = 700;
      if (fw === 'italic' || fw === 'bold_italic') style.fontStyle = 'italic';
      if (comp.strikethrough) style.textDecoration = 'line-through';
      return <div style={style}>{comp.text || 'Caption'}</div>;
    }

    case 'RichText': {
      const text = Array.isArray(comp.text) ? comp.text.join('') : (comp.text || '');
      return <div style={{ fontSize: 14, lineHeight: 1.5, color: '#3C3C3C' }}>{text}</div>;
    }

    case 'TextInput':
      return (
        <div>
          <InputLabel text={comp.label || 'Campo'} required={comp.required} />
          <div style={{
            background: INPUT_BG,
            border: `1px solid ${INPUT_BORDER}`,
            borderRadius: 8,
            padding: '10px 12px',
            fontSize: 14,
            color: '#999',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
          }}>
            <span style={{ flex: 1 }}>{comp['helper-text'] || `Ingresa ${(comp.label || '').toLowerCase()}`}</span>
            <InputTypeIcon inputType={comp['input-type']} />
          </div>
        </div>
      );

    case 'TextArea':
      return (
        <div>
          <InputLabel text={comp.label || 'Texto'} required={comp.required} />
          <div style={{
            background: INPUT_BG,
            border: `1px solid ${INPUT_BORDER}`,
            borderRadius: 8,
            padding: '10px 12px',
            fontSize: 14,
            color: '#999',
            minHeight: 72,
          }}>
            {comp['helper-text'] || 'Escribe aquí...'}
          </div>
        </div>
      );

    case 'Dropdown': {
      const items: any[] = Array.isArray(comp['data-source']) ? comp['data-source'] : [];
      const placeholder = items.length > 0 ? items[0].title : 'Seleccionar...';
      return (
        <div>
          <InputLabel text={comp.label || 'Selector'} required={comp.required} />
          <div style={{
            background: INPUT_BG,
            border: `1px solid ${INPUT_BORDER}`,
            borderRadius: 8,
            padding: '10px 12px',
            fontSize: 14,
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
          }}>
            <span style={{ color: '#999' }}>{placeholder}</span>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#999" strokeWidth="2" strokeLinecap="round"><polyline points="6 9 12 15 18 9" /></svg>
          </div>
        </div>
      );
    }

    case 'RadioButtonsGroup': {
      const items: any[] = Array.isArray(comp['data-source']) ? comp['data-source'] : [{ id: '1', title: 'Opción' }];
      return (
        <div>
          <InputLabel text={comp.label || 'Opciones'} required={comp.required} />
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            {items.map((item: any, idx: number) => (
              <div key={item.id || idx} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '6px 0' }}>
                <div style={{
                  width: 18, height: 18,
                  border: `2px solid ${idx === 0 ? GREEN : '#C4C4C4'}`,
                  borderRadius: '50%',
                  flexShrink: 0,
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                }}>
                  {idx === 0 && <div style={{ width: 10, height: 10, borderRadius: '50%', background: GREEN }} />}
                </div>
                <div>
                  <div style={{ fontSize: 14 }}>{item.title}</div>
                  {item.description && <div style={{ fontSize: 11, color: '#8A8A8A' }}>{item.description}</div>}
                </div>
              </div>
            ))}
          </div>
        </div>
      );
    }

    case 'CheckboxGroup': {
      const items: any[] = Array.isArray(comp['data-source']) ? comp['data-source'] : [{ id: '1', title: 'Opción' }];
      return (
        <div>
          <InputLabel text={comp.label || 'Casillas'} required={comp.required} />
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            {items.map((item: any, idx: number) => (
              <div key={item.id || idx} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '6px 0' }}>
                <div style={{
                  width: 18, height: 18,
                  border: `2px solid ${INPUT_BORDER}`,
                  borderRadius: 4,
                  flexShrink: 0,
                }} />
                <div>
                  <div style={{ fontSize: 14 }}>{item.title}</div>
                  {item.description && <div style={{ fontSize: 11, color: '#8A8A8A' }}>{item.description}</div>}
                </div>
              </div>
            ))}
          </div>
        </div>
      );
    }

    case 'DatePicker':
      return (
        <div>
          <InputLabel text={comp.label || 'Fecha'} required={comp.required} />
          <div style={{
            background: INPUT_BG,
            border: `1px solid ${INPUT_BORDER}`,
            borderRadius: 8,
            padding: '10px 12px',
            fontSize: 14,
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
          }}>
            <span style={{ color: '#999' }}>dd/mm/aaaa</span>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#999" strokeWidth="2" strokeLinecap="round">
              <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
              <line x1="16" y1="2" x2="16" y2="6" /><line x1="8" y1="2" x2="8" y2="6" /><line x1="3" y1="10" x2="21" y2="10" />
            </svg>
          </div>
          {comp['helper-text'] && <div style={{ fontSize: 11, color: '#8A8A8A', marginTop: 4 }}>{comp['helper-text']}</div>}
        </div>
      );

    case 'OptIn':
      return (
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10, padding: '4px 0' }}>
          <div style={{
            width: 18, height: 18,
            border: `2px solid ${INPUT_BORDER}`,
            borderRadius: 4,
            flexShrink: 0,
            marginTop: 1,
          }} />
          <span style={{ fontSize: 13, lineHeight: 1.4, color: '#3C3C3C' }}>
            {comp.label || 'Acepto los términos'}
            {comp['on-click-action'] && <span style={{ color: GREEN, marginLeft: 4, textDecoration: 'underline', cursor: 'pointer' }}>Leer más</span>}
          </span>
        </div>
      );

    case 'Image':
      return (
        <div style={{
          background: '#EAEAEA',
          borderRadius: 8,
          overflow: 'hidden',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          aspectRatio: String(comp['aspect-ratio'] || '1'),
        }}>
          {comp.src ? (
            <img src={String(comp.src)} alt={comp['alt-text'] || ''} style={{ width: '100%', height: '100%', objectFit: (comp['scale-type'] || 'contain') as any }} />
          ) : (
            <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="#bbb" strokeWidth="1.5">
              <rect x="3" y="3" width="18" height="18" rx="2" /><circle cx="8.5" cy="8.5" r="1.5" /><polyline points="21 15 16 10 5 21" />
            </svg>
          )}
        </div>
      );

    case 'EmbeddedLink':
      return (
        <div style={{ color: GREEN, fontSize: 14, textDecoration: 'underline', cursor: 'pointer' }}>
          {comp.text || 'Enlace'}
        </div>
      );

    case 'Footer':
      return (
        <button style={{
          width: '100%',
          padding: '13px 0',
          background: GREEN_LIGHT,
          color: '#fff',
          border: 'none',
          borderRadius: 24,
          fontSize: 15,
          fontWeight: 600,
          cursor: 'default',
          fontFamily: FONT,
          letterSpacing: 0.2,
        }}>
          {comp.label || 'Continuar'}
        </button>
      );

    case 'Form':
      if (!Array.isArray(comp.children)) return null;
      return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {comp.children.map((child: any, i: number) => (
            <PreviewComponent key={i} comp={child} onNavigate={onNavigate} />
          ))}
        </div>
      );

    case 'NavigationList': {
      const items: any[] = Array.isArray(comp['list-items']) ? comp['list-items'] : [];
      return (
        <div>
          {comp.label && <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>{comp.label}</div>}
          {comp.description && <div style={{ fontSize: 12, color: '#8A8A8A', marginBottom: 8 }}>{comp.description}</div>}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {items.map((item: any, idx: number) => {
              const main = item['main-content'] || {};
              const end = item.end || {};
              const action = item['on-click-action'] || comp['on-click-action'];
              const nextScreen = action?.next?.name;
              return (
                <div
                  key={item.id || idx}
                  onClick={() => nextScreen && onNavigate?.(nextScreen)}
                  style={{
                    background: '#fff',
                    border: `1px solid ${INPUT_BORDER}`,
                    borderRadius: 10,
                    padding: '12px 14px',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 10,
                    cursor: nextScreen ? 'pointer' : 'default',
                  }}
                >
                  {item.start?.image && (
                    <img src={item.start.image} alt={item.start['alt-text'] || ''} style={{ width: 36, height: 36, borderRadius: 6, objectFit: 'cover' }} />
                  )}
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontWeight: 600, fontSize: 14, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{main.title || 'Opción'}</div>
                    {main.description && <div style={{ fontSize: 12, color: '#8A8A8A', marginTop: 1 }}>{main.description}</div>}
                    {main.metadata && <div style={{ fontSize: 11, color: '#AEAEAE', marginTop: 1 }}>{main.metadata}</div>}
                  </div>
                  {(end.title || end.description) && (
                    <div style={{ textAlign: 'right', flexShrink: 0 }}>
                      {end.title && <div style={{ fontSize: 13, fontWeight: 500 }}>{end.title}</div>}
                      {end.description && <div style={{ fontSize: 11, color: '#8A8A8A' }}>{end.description}</div>}
                    </div>
                  )}
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#C4C4C4" strokeWidth="2.5" strokeLinecap="round" style={{ flexShrink: 0 }}>
                    <polyline points="9 18 15 12 9 6" />
                  </svg>
                </div>
              );
            })}
          </div>
        </div>
      );
    }

    case 'PhotoPicker':
      return (
        <div style={{
          border: `1px dashed ${INPUT_BORDER}`,
          borderRadius: 8,
          padding: '16px',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 6,
          color: '#8A8A8A',
        }}>
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#999" strokeWidth="1.5" strokeLinecap="round">
            <path d="M23 19a2 2 0 01-2 2H3a2 2 0 01-2-2V8a2 2 0 012-2h4l2-3h6l2 3h4a2 2 0 012 2z" />
            <circle cx="12" cy="13" r="4" />
          </svg>
          <span style={{ fontSize: 13 }}>{comp.label || 'Subir foto'}</span>
          {comp.description && <span style={{ fontSize: 11 }}>{comp.description}</span>}
        </div>
      );

    case 'DocumentPicker':
      return (
        <div style={{
          border: `1px dashed ${INPUT_BORDER}`,
          borderRadius: 8,
          padding: '16px',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 6,
          color: '#8A8A8A',
        }}>
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#999" strokeWidth="1.5" strokeLinecap="round">
            <path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z" /><polyline points="14 2 14 8 20 8" />
          </svg>
          <span style={{ fontSize: 13 }}>{comp.label || 'Subir documento'}</span>
          {comp.description && <span style={{ fontSize: 11 }}>{comp.description}</span>}
        </div>
      );

    case 'CalendarPicker':
      return (
        <div>
          <InputLabel text={comp.label || 'Fecha'} required={comp.required} />
          <div style={{
            background: INPUT_BG,
            border: `1px solid ${INPUT_BORDER}`,
            borderRadius: 8,
            padding: '10px 12px',
            fontSize: 14,
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
          }}>
            <span style={{ color: '#999' }}>{comp.mode === 'range' ? 'Inicio — Fin' : 'dd/mm/aaaa'}</span>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#999" strokeWidth="2" strokeLinecap="round">
              <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
              <line x1="16" y1="2" x2="16" y2="6" /><line x1="8" y1="2" x2="8" y2="6" /><line x1="3" y1="10" x2="21" y2="10" />
            </svg>
          </div>
        </div>
      );

    case 'ChipsSelector': {
      const items: any[] = Array.isArray(comp['data-source']) ? comp['data-source'] : [];
      return (
        <div>
          <InputLabel text={comp.label || 'Selección'} required={comp.required} />
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {items.map((item: any, idx: number) => (
              <div key={item.id || idx} style={{
                padding: '6px 14px',
                borderRadius: 16,
                border: `1px solid ${idx === 0 ? GREEN : INPUT_BORDER}`,
                background: idx === 0 ? '#E8F5E9' : '#fff',
                fontSize: 13,
                color: idx === 0 ? GREEN : '#3C3C3C',
              }}>
                {item.title}
              </div>
            ))}
          </div>
        </div>
      );
    }

    case 'ImageCarousel': {
      const images = Array.isArray(comp.images) ? comp.images as { src: string; 'alt-text': string }[] : [];
      return (
        <div style={{ display: 'flex', gap: 6, overflowX: 'auto', padding: '2px 0' }}>
          {images.map((img, i) => (
            <div key={i} style={{ minWidth: 180, height: 120, background: '#E8E8E8', borderRadius: 8, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
              {img.src ? <img src={img.src} alt={img['alt-text'] || ''} style={{ width: '100%', height: '100%', objectFit: 'cover', borderRadius: 8 }} /> : <span style={{ color: '#999', fontSize: 11 }}>{img['alt-text'] || `Imagen ${i + 1}`}</span>}
            </div>
          ))}
          {images.length === 0 && <div style={{ width: '100%', height: 100, background: '#E8E8E8', borderRadius: 8, display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#999', fontSize: 12 }}>Carrusel vacío</div>}
        </div>
      );
    }

    case 'If': {
      const thenComps = Array.isArray(comp.then) ? comp.then as any[] : [];
      const elseComps = Array.isArray(comp.else) ? comp.else as any[] : [];
      return (
        <div style={{ borderLeft: '2px solid #E0E2E6', paddingLeft: 8 }}>
          <div style={{ fontSize: 10, color: '#999', marginBottom: 4 }}>Si: {String(comp.condition || '...')}</div>
          {thenComps.map((c, i) => <PreviewComponent key={`t${i}`} comp={c} onNavigate={onNavigate} />)}
          {elseComps.length > 0 && (
            <>
              <div style={{ fontSize: 10, color: '#999', marginTop: 6, marginBottom: 4 }}>Sino:</div>
              {elseComps.map((c, i) => <PreviewComponent key={`e${i}`} comp={c} onNavigate={onNavigate} />)}
            </>
          )}
        </div>
      );
    }

    case 'Switch': {
      const cases = (comp.cases && typeof comp.cases === 'object') ? comp.cases as Record<string, any[]> : {};
      return (
        <div style={{ borderLeft: '2px solid #E0E2E6', paddingLeft: 8 }}>
          <div style={{ fontSize: 10, color: '#999', marginBottom: 4 }}>Switch: {String(comp.value || '...')}</div>
          {Object.entries(cases).map(([key, comps]) => (
            <div key={key}>
              <div style={{ fontSize: 10, color: '#667085', marginTop: 4 }}>Caso "{key}":</div>
              {Array.isArray(comps) && comps.map((c, i) => <PreviewComponent key={i} comp={c} onNavigate={onNavigate} />)}
            </div>
          ))}
        </div>
      );
    }

    default:
      return <div style={{ color: '#ccc', fontSize: 12, fontStyle: 'italic', padding: '4px 0' }}>[{type}]</div>;
  }
}

function InputLabel({ text, required }: { text: string; required?: boolean }) {
  return (
    <div style={{ fontSize: 13, color: LABEL_COLOR, marginBottom: 4, fontWeight: 500 }}>
      {text}{required && <span style={{ color: '#E53935', marginLeft: 2 }}>*</span>}
    </div>
  );
}

function InputTypeIcon({ inputType }: { inputType?: string }) {
  if (!inputType || inputType === 'text') return null;
  const icons: Record<string, string> = {
    password: 'M12 17a2 2 0 110-4 2 2 0 010 4zm6-7h-1V7a5 5 0 00-10 0v3H6a1 1 0 00-1 1v8a1 1 0 001 1h12a1 1 0 001-1v-8a1 1 0 00-1-1z',
    email: 'M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z M22 6l-10 7L2 6',
    phone: 'M22 16.92v3a2 2 0 01-2.18 2 19.79 19.79 0 01-8.63-3.07 19.5 19.5 0 01-6-6 19.79 19.79 0 01-3.07-8.67A2 2 0 014.11 2h3a2 2 0 012 1.72c.127.96.361 1.903.7 2.81a2 2 0 01-.45 2.11L8.09 9.91a16 16 0 006 6l1.27-1.27a2 2 0 012.11-.45c.907.339 1.85.573 2.81.7A2 2 0 0122 16.92z',
    number: '',
    passcode: '',
  };
  const d = icons[inputType];
  if (!d) return null;
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#999" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" style={{ flexShrink: 0 }}>
      <path d={d} />
    </svg>
  );
}

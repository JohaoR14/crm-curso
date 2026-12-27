import { useCallback, useEffect, useMemo, useState } from 'react';
import { IconChevronLeft, IconPlus, IconTrash } from '../../components/icons';
import { api, ApiError } from '../../lib/api';
import { appFrameClass } from '../../lib/useTheme';
import type { FlowValidationResult, User, WhatsAppFlowDetail } from '../../lib/types';
import { PhonePreview } from './PhonePreview';
import { ComponentPalette } from './ComponentPalette';
import { COMPONENT_CATALOG } from './flow-types';

type DataSourceItem = { id: string; title: string; description?: string };
type Action = { name: string; next?: { type: string; name: string }; payload?: Record<string, unknown> };
type AnyComp = Record<string, unknown>;

type FlowScreen = {
  id: string;
  title: string;
  terminal?: boolean;
  data?: Record<string, { type: string; __example__: string }>;
  layout: { type: 'SingleColumnLayout'; children: AnyComp[] };
};

type FlowJSON = {
  version: string;
  screens: FlowScreen[];
  data_api_version?: string;
  data_channel_uri?: string;
};

function parseFlowJson(json: string | null): FlowScreen[] {
  if (!json) return [];
  try {
    const parsed = JSON.parse(json) as FlowJSON;
    return (parsed.screens || []).map((s) => ({
      id: s.id,
      title: s.title || s.id,
      terminal: s.terminal,
      data: s.data,
      layout: s.layout || { type: 'SingleColumnLayout', children: [] },
    }));
  } catch { return []; }
}

function screensToFlowJson(screens: FlowScreen[], mode?: string): string {
  const flow: FlowJSON = {
    version: '6.0',
    screens: screens.map((s) => ({
      id: s.id,
      title: s.title,
      ...(s.terminal ? { terminal: true } : {}),
      ...(s.data && Object.keys(s.data).length ? { data: s.data } : {}),
      layout: s.layout,
    })),
  };
  if (mode === 'dynamic') {
    flow.data_api_version = '3.0';
  }
  return JSON.stringify(flow, null, 2);
}

function flattenChildren(children: AnyComp[]): AnyComp[] {
  const result: AnyComp[] = [];
  for (const c of children) {
    result.push(c);
    if (c.type === 'Form' && Array.isArray(c.children)) {
      result.push(...(c.children as AnyComp[]));
    }
  }
  return result;
}

function collectPayloadVars(screens: FlowScreen[], targetScreenId: string): string[] {
  const vars = new Set<string>();
  for (const s of screens) {
    const walk = (comps: AnyComp[]) => {
      for (const c of comps) {
        if (c.type === 'Form' && Array.isArray(c.children)) walk(c.children as AnyComp[]);
        const action = (c['on-click-action'] as Action | undefined);
        if (action?.next && (action.next as { name: string }).name === targetScreenId && action.payload) {
          for (const k of Object.keys(action.payload)) vars.add(k);
        }
        if (c.type === 'NavigationList' && Array.isArray(c['list-items'])) {
          for (const item of c['list-items'] as AnyComp[]) {
            const ia = item['on-click-action'] as Action | undefined;
            if (ia?.next && (ia.next as { name: string }).name === targetScreenId && ia.payload) {
              for (const k of Object.keys(ia.payload)) vars.add(k);
            }
          }
        }
      }
    };
    walk(s.layout.children);
  }
  return Array.from(vars);
}

type RoutingRule = {
  id: string;
  conditions: { field: string; operator: string; value: string }[];
  logic: 'and' | 'or';
  target_screen: string;
  data: Record<string, string>;
};

export function FlowEditorPage({ flowId, user, onBack }: { flowId: string; user: User; onBack: () => void }) {
  const [flow, setFlow] = useState<WhatsAppFlowDetail | null>(null);
  const [screens, setScreens] = useState<FlowScreen[]>([]);
  const [activeScreenIdx, setActiveScreenIdx] = useState(0);
  const [validation, setValidation] = useState<FlowValidationResult | null>(null);
  const [saving, setSaving] = useState(false);
  const [jsonMode, setJsonMode] = useState(false);
  const [rawJson, setRawJson] = useState('');
  const [dirty, setDirty] = useState(false);
  const [selectedCompPath, setSelectedCompPath] = useState<number[] | null>(null);
  const [flowMode, setFlowMode] = useState<'static' | 'dynamic'>('static');
  const [routingRules, setRoutingRules] = useState<RoutingRule[]>([]);
  const [publishingFlow, setPublishingFlow] = useState(false);
  const [publishMsg, setPublishMsg] = useState<{ kind: 'ok' | 'bad'; text: string } | null>(null);

  useEffect(() => {
    api.get<WhatsAppFlowDetail>(`/api/wa-flows/${flowId}`).then((f) => {
      setFlow(f);
      setFlowMode((f.mode === 'dynamic' ? 'dynamic' : 'static') as 'static' | 'dynamic');
      try {
        const rules = f.routing_rules_json ? JSON.parse(f.routing_rules_json) : [];
        setRoutingRules(Array.isArray(rules) ? rules : []);
      } catch { setRoutingRules([]); }
      const parsed = parseFlowJson(f.flow_json);
      if (parsed.length) {
        setScreens(parsed);
      } else {
        const defaultScreens: FlowScreen[] = [{
          id: 'WELCOME', title: 'Bienvenido', terminal: true,
          layout: { type: 'SingleColumnLayout', children: [
            { type: 'TextBody', text: 'Bienvenido a nuestro servicio.' },
            { type: 'Footer', label: 'Comenzar', 'on-click-action': { name: 'complete', payload: {} } },
          ] },
        }];
        setScreens(defaultScreens);
      }
      setRawJson(f.flow_json || '');
    });
  }, [flowId]);

  const activeScreen = screens[activeScreenIdx] || screens[0];
  const screenIds = useMemo(() => screens.map((s) => s.id), [screens]);

  const save = useCallback(async (): Promise<boolean> => {
    setSaving(true);
    const json = jsonMode ? rawJson : screensToFlowJson(screens, flowMode);
    let ok = true;
    try {
      const updated = await api.put<WhatsAppFlowDetail>(`/api/wa-flows/${flowId}`, {
        flow_json: json,
        mode: flowMode,
        routing_rules_json: flowMode === 'dynamic' ? JSON.stringify(routingRules) : null,
      });
      setFlow(updated);
      setDirty(false);
      const result = await api.post<FlowValidationResult>(`/api/wa-flows/${flowId}/validate`);
      setValidation(result);
    } catch (err: unknown) {
      ok = false;
      const text = err instanceof Error && err.message ? err.message : 'Error desconocido';
      setPublishMsg({ kind: 'bad', text: `No se pudo guardar el flow: ${text}` });
    }
    setSaving(false);
    return ok;
  }, [flowId, screens, jsonMode, rawJson, flowMode, routingRules]);

  const publish = useCallback(async () => {
    if (!confirm('¿Publicar este flow en Meta? Una vez publicado no se puede editar.')) return;
    setPublishingFlow(true);
    setPublishMsg(null);
    try {
      if (dirty && !(await save())) return;
      await api.post(`/api/wa-flows/${flowId}/publish`);
      setPublishMsg({ kind: 'ok', text: 'Flow publicado exitosamente.' });
      setFlow((prev) => prev ? { ...prev, status: 'published' } : prev);
    } catch (err: unknown) {
      let text = 'Error al publicar.';
      if (err instanceof ApiError) {
        text = err.message;
        const d = err.detail as Record<string, unknown> | undefined;
        if (d && Array.isArray(d.errors)) text += ':\n• ' + (d.errors as string[]).join('\n• ');
      } else if (err instanceof Error) {
        text = err.message;
      }
      setPublishMsg({ kind: 'bad', text });
    } finally {
      setPublishingFlow(false);
    }
  }, [flowId, dirty, save]);

  const updateScreens = (fn: (prev: FlowScreen[]) => FlowScreen[]) => {
    setScreens(fn);
    setDirty(true);
  };

  const addScreen = () => {
    const id = `SCREEN_${screens.length + 1}`;
    updateScreens((prev) => {
      const next = prev.map((s) => ({ ...s, terminal: false }));
      next.push({
        id, title: `Pantalla ${screens.length + 1}`, terminal: true,
        layout: { type: 'SingleColumnLayout', children: [
          { type: 'Footer', label: 'Enviar', 'on-click-action': { name: 'complete', payload: {} } },
        ] },
      });
      return next;
    });
    setActiveScreenIdx(screens.length);
  };

  const removeScreen = (idx: number) => {
    if (screens.length <= 1) return;
    updateScreens((prev) => {
      const next = prev.filter((_, i) => i !== idx);
      if (!next.some((s) => s.terminal)) next[next.length - 1].terminal = true;
      return next;
    });
    setActiveScreenIdx(Math.min(activeScreenIdx, screens.length - 2));
    setSelectedCompPath(null);
  };

  const updateScreen = (idx: number, patch: Partial<FlowScreen>) => {
    updateScreens((prev) => prev.map((s, i) => i === idx ? { ...s, ...patch } : s));
  };

  const getCompAtPath = (path: number[]): AnyComp | null => {
    if (!activeScreen) return null;
    let comps = activeScreen.layout.children;
    for (let i = 0; i < path.length - 1; i++) {
      const c = comps[path[i]];
      if (c?.type === 'Form' && Array.isArray(c.children)) comps = c.children as AnyComp[];
      else return null;
    }
    return comps[path[path.length - 1]] || null;
  };

  const updateCompAtPath = (path: number[], patch: Record<string, unknown>) => {
    const update = (comps: AnyComp[], depth: number): AnyComp[] => {
      return comps.map((c, i) => {
        if (i !== path[depth]) return c;
        if (depth === path.length - 1) return { ...c, ...patch };
        if (c.type === 'Form' && Array.isArray(c.children)) {
          return { ...c, children: update(c.children as AnyComp[], depth + 1) };
        }
        return c;
      });
    };
    updateScreen(activeScreenIdx, {
      layout: { ...activeScreen.layout, children: update(activeScreen.layout.children, 0) },
    });
  };

  const removeCompAtPath = (path: number[]) => {
    const remove = (comps: AnyComp[], depth: number): AnyComp[] => {
      if (depth === path.length - 1) return comps.filter((_, i) => i !== path[depth]);
      return comps.map((c, i) => {
        if (i !== path[depth]) return c;
        if (c.type === 'Form' && Array.isArray(c.children)) {
          return { ...c, children: remove(c.children as AnyComp[], depth + 1) };
        }
        return c;
      });
    };
    updateScreen(activeScreenIdx, {
      layout: { ...activeScreen.layout, children: remove(activeScreen.layout.children, 0) },
    });
    setSelectedCompPath(null);
  };

  const addComponent = (comp: AnyComp) => {
    if (selectedCompPath && getCompAtPath(selectedCompPath)?.type === 'Form') {
      const form = getCompAtPath(selectedCompPath) as AnyComp;
      const children = [...(Array.isArray(form.children) ? form.children as AnyComp[] : []), comp];
      updateCompAtPath(selectedCompPath, { children });
    } else {
      const children = [...activeScreen.layout.children];
      const footerIdx = children.findIndex((c) => c.type === 'Footer');
      if (footerIdx >= 0) children.splice(footerIdx, 0, comp);
      else children.push(comp);
      updateScreen(activeScreenIdx, { layout: { ...activeScreen.layout, children } });
    }
  };

  const moveComp = (path: number[], dir: -1 | 1) => {
    const move = (comps: AnyComp[], depth: number): AnyComp[] => {
      if (depth === path.length - 1) {
        const idx = path[depth];
        const target = idx + dir;
        if (target < 0 || target >= comps.length) return comps;
        const arr = [...comps];
        [arr[idx], arr[target]] = [arr[target], arr[idx]];
        return arr;
      }
      return comps.map((c, i) => {
        if (i !== path[depth]) return c;
        if (c.type === 'Form' && Array.isArray(c.children)) {
          return { ...c, children: move(c.children as AnyComp[], depth + 1) };
        }
        return c;
      });
    };
    updateScreen(activeScreenIdx, {
      layout: { ...activeScreen.layout, children: move(activeScreen.layout.children, 0) },
    });
    const newPath = [...path];
    newPath[newPath.length - 1] += dir;
    setSelectedCompPath(newPath);
  };

  const previewNavigate = (screenId: string) => {
    const idx = screens.findIndex((s) => s.id === screenId);
    if (idx >= 0) setActiveScreenIdx(idx);
  };

  if (!flow) return <div style={{ padding: 24 }}><p style={{ color: 'var(--fg2)' }}>Cargando...</p></div>;

  const selectedComp = selectedCompPath ? getCompAtPath(selectedCompPath) : null;

  return (
    <div className={appFrameClass()} style={{ height: '100dvh', display: 'flex', flexDirection: 'column', background: 'var(--bg)' }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 16px', borderBottom: '1px solid var(--border)', background: 'var(--bg2)', flexShrink: 0 }}>
        <button className="btn" onClick={onBack} style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <IconChevronLeft size={14} /> Volver
        </button>
        <h3 style={{ margin: 0, fontSize: 16, fontWeight: 600, flex: 1 }}>{flow.name}</h3>
        <span style={{ fontSize: 12, color: flow.status === 'published' ? 'var(--ok)' : 'var(--fg2)', textTransform: 'capitalize' }}>{flow.status}</span>
        <select className="input" value={flowMode} onChange={(e) => { setFlowMode(e.target.value as 'static' | 'dynamic'); setDirty(true); }} style={{ fontSize: 12, padding: '3px 8px', width: 'auto' }}>
          <option value="static">Estático</option>
          <option value="dynamic">Dinámico</option>
        </select>
        <label style={{ fontSize: 13, display: 'flex', alignItems: 'center', gap: 4, cursor: 'pointer' }}>
          <input type="checkbox" checked={jsonMode} onChange={(e) => {
            setJsonMode(e.target.checked);
            if (e.target.checked) setRawJson(screensToFlowJson(screens, flowMode));
            else {
              const parsed = parseFlowJson(rawJson);
              if (parsed.length) setScreens(parsed);
            }
          }} />
          JSON
        </label>
        <button className="btn p" onClick={save} disabled={saving}>
          {saving ? 'Guardando...' : dirty ? 'Guardar *' : 'Guardar'}
        </button>
        {flow.status !== 'published' && (
          <button className="btn" onClick={publish} disabled={publishingFlow} style={{ background: 'var(--ok)', color: '#fff', border: 'none', padding: '6px 14px', borderRadius: 6, fontWeight: 600, fontSize: 13 }}>
            {publishingFlow ? 'Publicando...' : 'Publicar'}
          </button>
        )}
      </div>

      {/* Publish message */}
      {publishMsg && (
        <div style={{ padding: '8px 16px', fontSize: 13, background: publishMsg.kind === 'ok' ? '#e8f5e9' : '#fce4ec', borderBottom: '1px solid var(--border)', display: 'flex', alignItems: 'center', gap: 8, whiteSpace: 'pre-line' }}>
          <span style={{ flex: 1, color: publishMsg.kind === 'ok' ? '#2e7d32' : '#c62828' }}>{publishMsg.kind === 'ok' ? '✓' : '✗'} {publishMsg.text}</span>
          <button onClick={() => setPublishMsg(null)} style={{ background: 'none', border: 'none', cursor: 'pointer', fontWeight: 700, color: publishMsg.kind === 'ok' ? '#2e7d32' : '#c62828', fontSize: 14 }}>×</button>
        </div>
      )}

      {/* Validation bar */}
      {validation && (
        <div style={{ padding: '6px 16px', fontSize: 12, background: validation.valid ? '#e8f5e9' : '#fce4ec', borderBottom: '1px solid var(--border)', display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          {validation.valid
            ? <span style={{ color: '#2e7d32' }}>Flow válido ✓</span>
            : validation.errors.map((e, i) => <span key={i} style={{ color: '#c62828' }}>✗ {e}</span>)}
          {validation.warnings.map((w, i) => <span key={`w${i}`} style={{ color: '#e65100' }}>⚠ {w}</span>)}
        </div>
      )}

      {/* Body */}
      <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>
        {jsonMode ? (
          <textarea
            value={rawJson}
            onChange={(e) => { setRawJson(e.target.value); setDirty(true); }}
            style={{ flex: 1, fontFamily: 'monospace', fontSize: 13, padding: 16, border: 'none', background: 'var(--bg)', color: 'var(--fg)', resize: 'none' }}
            spellCheck={false}
          />
        ) : (
          <>
            {/* Left: Component Palette */}
            <div style={{ width: 200, borderRight: '1px solid var(--border)', overflowY: 'auto', padding: 10, flexShrink: 0 }}>
              <ComponentPalette onAdd={addComponent} />
            </div>

            {/* Center: Screen Editor */}
            <div style={{ flex: 1, overflowY: 'auto', padding: 16 }}>
              {/* Screen tabs */}
              <div style={{ display: 'flex', gap: 4, marginBottom: 12, flexWrap: 'wrap', alignItems: 'center' }}>
                {screens.map((s, i) => (
                  <div key={s.id} style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                    <button
                      className={i === activeScreenIdx ? 'btn p' : 'btn'}
                      onClick={() => { setActiveScreenIdx(i); setSelectedCompPath(null); }}
                      style={{ fontSize: 12, padding: '4px 10px' }}
                    >
                      {s.title || s.id}
                      {s.terminal ? ' ●' : ''}
                    </button>
                    {screens.length > 1 && (
                      <button className="btn" onClick={() => removeScreen(i)} style={{ padding: '2px 4px', fontSize: 10, color: 'var(--bad)' }} title="Eliminar">×</button>
                    )}
                  </div>
                ))}
                <button className="btn" onClick={addScreen} style={{ fontSize: 12, padding: '4px 8px' }} title="Nueva pantalla">
                  <IconPlus size={12} />
                </button>
              </div>

              {/* Screen properties */}
              {activeScreen && (
                <div style={{ display: 'flex', gap: 10, marginBottom: 14, flexWrap: 'wrap', alignItems: 'center' }}>
                  <label style={{ fontSize: 13 }}>
                    ID: <input className="input" value={activeScreen.id} onChange={(e) => updateScreen(activeScreenIdx, { id: e.target.value.replace(/\s/g, '_').toUpperCase() })} style={{ width: 120 }} />
                  </label>
                  <label style={{ fontSize: 13 }}>
                    Título: <input className="input" value={activeScreen.title} onChange={(e) => updateScreen(activeScreenIdx, { title: e.target.value })} style={{ width: 160 }} />
                  </label>
                  <label style={{ fontSize: 13, display: 'flex', alignItems: 'center', gap: 4, cursor: 'pointer' }}>
                    <input type="checkbox" checked={!!activeScreen.terminal} onChange={(e) => updateScreen(activeScreenIdx, { terminal: e.target.checked })} />
                    Terminal
                  </label>
                </div>
              )}

              {/* Component tree */}
              {activeScreen && (
                <ComponentTree
                  components={activeScreen.layout.children}
                  path={[]}
                  selectedPath={selectedCompPath}
                  onSelect={setSelectedCompPath}
                  onRemove={removeCompAtPath}
                  onMove={moveComp}
                  screenIds={screenIds}
                />
              )}

              {activeScreen && activeScreen.layout.children.length === 0 && (
                <p style={{ color: 'var(--fg2)', textAlign: 'center', padding: 24, fontSize: 14 }}>
                  Haz clic en un componente de la paleta para agregarlo.
                </p>
              )}

              {/* Dynamic routing rules panel */}
              {flowMode === 'dynamic' && (
                <RoutingRulesPanel
                  rules={routingRules}
                  onChange={(r) => { setRoutingRules(r); setDirty(true); }}
                  screens={screens}
                />
              )}
            </div>

            {/* Right panel: Properties or Preview */}
            <div style={{ width: 340, borderLeft: '1px solid var(--border)', display: 'flex', flexDirection: 'column', flexShrink: 0 }}>
              {selectedComp ? (
                <div style={{ flex: 1, overflowY: 'auto', padding: 12 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                    <span style={{ fontWeight: 600, fontSize: 14 }}>{String(selectedComp.type)}</span>
                    <button className="btn" onClick={() => setSelectedCompPath(null)} style={{ fontSize: 11, padding: '2px 8px' }}>Vista previa</button>
                  </div>
                  <PropertyEditor
                    comp={selectedComp}
                    onChange={(patch) => updateCompAtPath(selectedCompPath!, patch)}
                    screenIds={screenIds}
                    currentScreenId={activeScreen.id}
                    allScreens={screens}
                  />
                </div>
              ) : (
                <div style={{ flex: 1, overflowY: 'auto', padding: 12, display: 'flex', justifyContent: 'center', alignItems: 'flex-start', paddingTop: 20 }}>
                  <PhonePreview screen={activeScreen} allScreens={screens} onNavigate={previewNavigate} />
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

/* === Component Tree === */

function ComponentTree({ components, path, selectedPath, onSelect, onRemove, onMove, screenIds }: {
  components: AnyComp[];
  path: number[];
  selectedPath: number[] | null;
  onSelect: (path: number[]) => void;
  onRemove: (path: number[]) => void;
  onMove: (path: number[], dir: -1 | 1) => void;
  screenIds: string[];
}) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      {components.map((comp, i) => {
        const compPath = [...path, i];
        const isSelected = selectedPath?.join(',') === compPath.join(',');
        const type = String(comp.type || 'Unknown');
        const catEntry = COMPONENT_CATALOG.find((c) => c.type === type);
        const icon = catEntry?.icon || '?';
        const label = compLabel(comp);
        const isForm = type === 'Form';

        return (
          <div key={i}>
            <div
              onClick={() => onSelect(compPath)}
              style={{
                padding: '6px 10px',
                borderRadius: 6,
                border: isSelected ? '2px solid var(--accent, #075E54)' : '1px solid var(--border)',
                background: isSelected ? 'var(--bg2)' : 'transparent',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                fontSize: 13,
              }}
            >
              <span style={{ fontSize: 14 }}>{icon}</span>
              <span style={{ flex: 1, fontWeight: 500 }}>{type}</span>
              <span style={{ fontSize: 11, color: 'var(--fg2)', maxWidth: 120, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{label}</span>
              <div style={{ display: 'flex', gap: 2 }} onClick={(e) => e.stopPropagation()}>
                <button className="btn" onClick={() => onMove(compPath, -1)} disabled={i === 0} style={{ padding: '1px 4px', fontSize: 10 }}>↑</button>
                <button className="btn" onClick={() => onMove(compPath, 1)} disabled={i === components.length - 1} style={{ padding: '1px 4px', fontSize: 10 }}>↓</button>
                <button className="btn" onClick={() => onRemove(compPath)} style={{ padding: '1px 4px', fontSize: 10, color: 'var(--bad)' }}>×</button>
              </div>
            </div>
            {isForm && Array.isArray(comp.children) && (
              <div style={{ marginLeft: 16, marginTop: 4, borderLeft: '2px solid var(--border)', paddingLeft: 8 }}>
                <ComponentTree
                  components={comp.children as AnyComp[]}
                  path={compPath}
                  selectedPath={selectedPath}
                  onSelect={onSelect}
                  onRemove={onRemove}
                  onMove={onMove}
                  screenIds={screenIds}
                />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function compLabel(comp: AnyComp): string {
  if (comp.text) return String(comp.text).slice(0, 30);
  if (comp.label) return String(comp.label).slice(0, 30);
  if (comp.name) return String(comp.name);
  return '';
}

/* === Property Editor === */

function PropertyEditor({ comp, onChange, screenIds, currentScreenId, allScreens }: {
  comp: AnyComp;
  onChange: (patch: Record<string, unknown>) => void;
  screenIds: string[];
  currentScreenId: string;
  allScreens: FlowScreen[];
}) {
  const type = String(comp.type);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {/* Common text props */}
      {hasTextProp(type) && (
        <PropField label="Texto" required>
          {type === 'TextBody' || type === 'RichText' ? (
            <textarea className="input" value={String(comp.text || '')} onChange={(e) => onChange({ text: e.target.value })} style={{ width: '100%', minHeight: 60, fontFamily: 'inherit', fontSize: 13 }} />
          ) : (
            <input className="input" value={String(comp.text || '')} onChange={(e) => onChange({ text: e.target.value })} style={{ width: '100%' }} />
          )}
        </PropField>
      )}

      {/* Name prop */}
      {hasNameProp(type) && (
        <PropField label="Nombre (name)" required>
          <input className="input" value={String(comp.name || '')} onChange={(e) => onChange({ name: e.target.value.replace(/\s/g, '_') })} style={{ width: '100%' }} />
        </PropField>
      )}

      {/* Label prop */}
      {hasLabelProp(type) && (
        <PropField label="Etiqueta (label)" required>
          <input className="input" value={String(comp.label || '')} onChange={(e) => onChange({ label: e.target.value })} style={{ width: '100%' }} />
        </PropField>
      )}

      {/* Type-specific props */}
      {type === 'TextInput' && (
        <>
          <PropField label="Tipo de input">
            <select className="input" value={String(comp['input-type'] || 'text')} onChange={(e) => onChange({ 'input-type': e.target.value })} style={{ width: '100%' }}>
              {['text', 'number', 'email', 'password', 'passcode', 'phone'].map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </PropField>
          <PropField label="Texto de ayuda">
            <input className="input" value={String(comp['helper-text'] || '')} onChange={(e) => onChange({ 'helper-text': e.target.value })} style={{ width: '100%' }} />
          </PropField>
          <PropField label="Requerido">
            <input type="checkbox" checked={!!comp.required} onChange={(e) => onChange({ required: e.target.checked })} />
          </PropField>
        </>
      )}

      {type === 'TextArea' && (
        <>
          <PropField label="Texto de ayuda">
            <input className="input" value={String(comp['helper-text'] || '')} onChange={(e) => onChange({ 'helper-text': e.target.value })} style={{ width: '100%' }} />
          </PropField>
          <PropField label="Requerido">
            <input type="checkbox" checked={!!comp.required} onChange={(e) => onChange({ required: e.target.checked })} />
          </PropField>
        </>
      )}

      {type === 'TextBody' && (
        <PropField label="Peso de fuente">
          <select className="input" value={String(comp['font-weight'] || 'normal')} onChange={(e) => onChange({ 'font-weight': e.target.value })} style={{ width: '100%' }}>
            {['normal', 'bold', 'italic', 'bold_italic'].map((w) => <option key={w} value={w}>{w}</option>)}
          </select>
        </PropField>
      )}

      {/* Data source editor for Dropdown, Radio, Checkbox */}
      {hasDataSource(type) && (
        <DataSourceEditor
          items={(Array.isArray(comp['data-source']) ? comp['data-source'] : []) as DataSourceItem[]}
          onChange={(items) => onChange({ 'data-source': items })}
          label={type === 'CheckboxGroup' ? 'Opciones (casillas)' : type === 'RadioButtonsGroup' ? 'Opciones (radio)' : 'Opciones'}
        />
      )}

      {/* NavigationList items */}
      {type === 'NavigationList' && (
        <NavigationListEditor
          items={(Array.isArray(comp['list-items']) ? comp['list-items'] : []) as AnyComp[]}
          onChange={(items) => onChange({ 'list-items': items })}
          screenIds={screenIds}
        />
      )}

      {/* Footer action */}
      {type === 'Footer' && (
        <ActionEditor
          action={(comp['on-click-action'] as Action) || { name: 'complete', payload: {} }}
          onChange={(a) => onChange({ 'on-click-action': a })}
          screenIds={screenIds}
          isTerminalAllowed={true}
          allScreens={allScreens}
        />
      )}

      {/* EmbeddedLink action */}
      {type === 'EmbeddedLink' && (
        <ActionEditor
          action={(comp['on-click-action'] as Action) || { name: 'navigate', next: { type: 'screen', name: '' }, payload: {} }}
          onChange={(a) => onChange({ 'on-click-action': a })}
          screenIds={screenIds}
          isTerminalAllowed={false}
          allScreens={allScreens}
        />
      )}

      {/* Required for inputs */}
      {(type === 'Dropdown' || type === 'RadioButtonsGroup' || type === 'CheckboxGroup' || type === 'DatePicker' || type === 'OptIn') && (
        <PropField label="Requerido">
          <input type="checkbox" checked={!!comp.required} onChange={(e) => onChange({ required: e.target.checked })} />
        </PropField>
      )}

      {/* CalendarPicker specific */}
      {type === 'CalendarPicker' && (
        <>
          <PropField label="Modo">
            <select className="input" value={String(comp.mode || 'single')} onChange={(e) => onChange({ mode: e.target.value })} style={{ width: '100%' }}>
              <option value="single">Simple</option>
              <option value="range">Rango</option>
            </select>
          </PropField>
          <PropField label="Días permitidos">
            <input className="input" value={String(Array.isArray(comp['include-days']) ? (comp['include-days'] as string[]).join(', ') : '')} onChange={(e) => onChange({ 'include-days': e.target.value.split(',').map((s) => s.trim()).filter(Boolean) })} style={{ width: '100%', fontSize: 12 }} placeholder="Mon, Tue, Wed, ..." />
          </PropField>
        </>
      )}

      {/* DatePicker specific */}
      {(type === 'DatePicker' || type === 'CalendarPicker') && (
        <>
          <PropField label="Fecha mínima">
            <input className="input" type="date" value={String(comp['min-date'] || '')} onChange={(e) => onChange({ 'min-date': e.target.value })} style={{ width: '100%' }} />
          </PropField>
          <PropField label="Fecha máxima">
            <input className="input" type="date" value={String(comp['max-date'] || '')} onChange={(e) => onChange({ 'max-date': e.target.value })} style={{ width: '100%' }} />
          </PropField>
        </>
      )}

      {/* Image */}
      {type === 'Image' && (
        <>
          <PropField label="Imagen (base64 data:URI)">
            <textarea className="input" value={String(comp.src || '')} onChange={(e) => onChange({ src: e.target.value })} style={{ width: '100%', minHeight: 40, fontFamily: 'monospace', fontSize: 11 }} placeholder="data:image/png;base64,..." />
          </PropField>
          <PropField label="Alt text">
            <input className="input" value={String(comp['alt-text'] || '')} onChange={(e) => onChange({ 'alt-text': e.target.value })} style={{ width: '100%' }} />
          </PropField>
        </>
      )}

      {/* PhotoPicker / DocumentPicker */}
      {(type === 'PhotoPicker' || type === 'DocumentPicker') && (
        <PropField label="Descripción">
          <input className="input" value={String(comp.description || '')} onChange={(e) => onChange({ description: e.target.value })} style={{ width: '100%' }} />
        </PropField>
      )}

      {/* ImageCarousel */}
      {type === 'ImageCarousel' && (
        <>
          <PropField label="Aspecto">
            <select className="input" value={String(comp['aspect-ratio'] || '4:3')} onChange={(e) => onChange({ 'aspect-ratio': e.target.value })} style={{ width: '100%' }}>
              <option value="4:3">4:3</option>
              <option value="16:9">16:9</option>
            </select>
          </PropField>
          <ImageCarouselEditor
            images={(Array.isArray(comp.images) ? comp.images : []) as { src: string; 'alt-text': string }[]}
            onChange={(images) => onChange({ images })}
          />
        </>
      )}

      {/* If editor */}
      {type === 'If' && (
        <IfEditor comp={comp} onChange={onChange} availableFields={collectScreenFields(allScreens, currentScreenId)} />
      )}

      {/* Switch editor */}
      {type === 'Switch' && (
        <SwitchEditor comp={comp} onChange={onChange} availableFields={collectScreenFields(allScreens, currentScreenId)} />
      )}

      {/* Visibility */}
      {type !== 'Form' && (
        <PropField label="Visible">
          <input type="checkbox" checked={comp.visible !== false} onChange={(e) => onChange({ visible: e.target.checked })} />
        </PropField>
      )}

      {/* Raw JSON fallback */}
      <details style={{ marginTop: 8 }}>
        <summary style={{ fontSize: 11, color: 'var(--fg2)', cursor: 'pointer' }}>JSON del componente</summary>
        <textarea
          className="input"
          value={JSON.stringify(comp, null, 2)}
          onChange={(e) => {
            try { const parsed = JSON.parse(e.target.value); onChange(parsed); } catch { /* wait for valid */ }
          }}
          style={{ width: '100%', minHeight: 100, fontFamily: 'monospace', fontSize: 11, marginTop: 4 }}
          spellCheck={false}
        />
      </details>
    </div>
  );
}

/* === Sub-editors === */

function PropField({ label, required, children }: { label: string; required?: boolean; children: React.ReactNode }) {
  return (
    <div>
      <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 3 }}>{label}{required ? ' *' : ''}</div>
      {children}
    </div>
  );
}

function DataSourceEditor({ items, onChange, label }: { items: DataSourceItem[]; onChange: (items: DataSourceItem[]) => void; label: string }) {
  const add = () => onChange([...items, { id: `opt_${items.length + 1}`, title: `Opción ${items.length + 1}` }]);
  const remove = (idx: number) => onChange(items.filter((_, i) => i !== idx));
  const update = (idx: number, patch: Partial<DataSourceItem>) => onChange(items.map((item, i) => i === idx ? { ...item, ...patch } : item));

  return (
    <div>
      <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 4 }}>{label}</div>
      {items.map((item, i) => (
        <div key={i} style={{ display: 'flex', gap: 4, marginBottom: 3, alignItems: 'center' }}>
          <input className="input" value={item.id} onChange={(e) => update(i, { id: e.target.value })} style={{ width: 80, fontSize: 12 }} placeholder="id" />
          <input className="input" value={item.title} onChange={(e) => update(i, { title: e.target.value })} style={{ flex: 1, fontSize: 12 }} placeholder="Título" />
          <button className="btn" onClick={() => remove(i)} style={{ padding: '2px 4px', fontSize: 10, color: 'var(--bad)' }}>×</button>
        </div>
      ))}
      <button className="btn" onClick={add} style={{ fontSize: 11, padding: '3px 8px' }}>+ Opción</button>
    </div>
  );
}

function NavigationListEditor({ items, onChange, screenIds }: { items: AnyComp[]; onChange: (items: AnyComp[]) => void; screenIds: string[] }) {
  const add = () => onChange([...items, {
    id: `item_${items.length + 1}`,
    'main-content': { title: `Elemento ${items.length + 1}` },
    'on-click-action': { name: 'navigate', next: { type: 'screen', name: screenIds[1] || screenIds[0] || '' }, payload: {} },
  }]);
  const remove = (idx: number) => onChange(items.filter((_, i) => i !== idx));
  const updateItem = (idx: number, patch: AnyComp) => onChange(items.map((item, i) => i === idx ? { ...item, ...patch } : item));

  return (
    <div>
      <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 4 }}>Elementos de navegación</div>
      {items.map((item, i) => {
        const mc = (item['main-content'] as { title?: string; description?: string }) || {};
        const action = (item['on-click-action'] as Action) || {};
        return (
          <div key={i} style={{ border: '1px solid var(--border)', borderRadius: 6, padding: 8, marginBottom: 6 }}>
            <div style={{ display: 'flex', gap: 4, marginBottom: 4, alignItems: 'center' }}>
              <input className="input" value={String(item.id || '')} onChange={(e) => updateItem(i, { id: e.target.value })} style={{ width: 80, fontSize: 12 }} placeholder="id" />
              <input className="input" value={mc.title || ''} onChange={(e) => updateItem(i, { 'main-content': { ...mc, title: e.target.value } })} style={{ flex: 1, fontSize: 12 }} placeholder="Título" />
              <button className="btn" onClick={() => remove(i)} style={{ padding: '2px 4px', fontSize: 10, color: 'var(--bad)' }}>×</button>
            </div>
            <input className="input" value={mc.description || ''} onChange={(e) => updateItem(i, { 'main-content': { ...mc, description: e.target.value } })} style={{ width: '100%', fontSize: 11, marginBottom: 4 }} placeholder="Descripción (opcional)" />
            <div style={{ display: 'flex', gap: 4, alignItems: 'center', fontSize: 11 }}>
              <span style={{ color: 'var(--fg2)' }}>→</span>
              <select className="input" value={action.next?.name || ''} onChange={(e) => updateItem(i, { 'on-click-action': { ...action, name: 'navigate', next: { type: 'screen', name: e.target.value } } })} style={{ flex: 1, fontSize: 11 }}>
                <option value="">— pantalla —</option>
                {screenIds.map((id) => <option key={id} value={id}>{id}</option>)}
              </select>
            </div>
          </div>
        );
      })}
      <button className="btn" onClick={add} style={{ fontSize: 11, padding: '3px 8px' }}>+ Elemento</button>
    </div>
  );
}

function ActionEditor({ action, onChange, screenIds, isTerminalAllowed, allScreens }: {
  action: Action;
  onChange: (a: Action) => void;
  screenIds: string[];
  isTerminalAllowed: boolean;
  allScreens: FlowScreen[];
}) {
  const actionTypes = isTerminalAllowed
    ? [{ value: 'navigate', label: 'Navegar a pantalla' }, { value: 'complete', label: 'Completar flow' }, { value: 'data_exchange', label: 'Data exchange' }]
    : [{ value: 'navigate', label: 'Navegar a pantalla' }, { value: 'data_exchange', label: 'Data exchange' }];

  return (
    <div>
      <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 4 }}>Acción del botón</div>
      <select className="input" value={action.name} onChange={(e) => {
        const name = e.target.value;
        if (name === 'navigate') onChange({ name, next: { type: 'screen', name: screenIds[0] || '' }, payload: {} });
        else onChange({ name, payload: {} });
      }} style={{ width: '100%', fontSize: 12, marginBottom: 6 }}>
        {actionTypes.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
      </select>

      {action.name === 'navigate' && (
        <div style={{ marginBottom: 6 }}>
          <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 3 }}>Pantalla destino</div>
          <select className="input" value={action.next?.name || ''} onChange={(e) => onChange({ ...action, next: { type: 'screen', name: e.target.value } })} style={{ width: '100%', fontSize: 12 }}>
            <option value="">— seleccionar —</option>
            {screenIds.map((id) => <option key={id} value={id}>{id}</option>)}
          </select>
        </div>
      )}

      <PayloadEditor
        payload={(action.payload || {}) as Record<string, string>}
        onChange={(payload) => onChange({ ...action, payload })}
      />
    </div>
  );
}

function PayloadEditor({ payload, onChange }: { payload: Record<string, string>; onChange: (p: Record<string, string>) => void }) {
  const entries = Object.entries(payload);
  const add = () => onChange({ ...payload, [`campo_${entries.length + 1}`]: '' });
  const remove = (key: string) => {
    const next = { ...payload };
    delete next[key];
    onChange(next);
  };
  const updateKey = (oldKey: string, newKey: string) => {
    const next: Record<string, string> = {};
    for (const [k, v] of Object.entries(payload)) next[k === oldKey ? newKey : k] = v;
    onChange(next);
  };
  const updateVal = (key: string, val: string) => onChange({ ...payload, [key]: val });

  return (
    <div>
      <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 3 }}>Payload</div>
      {entries.map(([key, val]) => (
        <div key={key} style={{ display: 'flex', gap: 3, marginBottom: 3, alignItems: 'center' }}>
          <input className="input" value={key} onChange={(e) => updateKey(key, e.target.value)} style={{ width: 90, fontSize: 11 }} />
          <input className="input" value={val} onChange={(e) => updateVal(key, e.target.value)} style={{ flex: 1, fontSize: 11 }} placeholder="${form.campo}" />
          <button className="btn" onClick={() => remove(key)} style={{ padding: '2px 4px', fontSize: 10, color: 'var(--bad)' }}>×</button>
        </div>
      ))}
      <button className="btn" onClick={add} style={{ fontSize: 11, padding: '2px 6px' }}>+ Campo</button>
    </div>
  );
}

/* === If / Switch Editors === */

type AvailableField = { ref: string; label: string; source: 'form' | 'data'; options?: { id: string; title: string }[] };

function collectScreenFields(allScreens: FlowScreen[], currentScreenId: string): AvailableField[] {
  const fields: AvailableField[] = [];
  const currentScreen = allScreens.find((s) => s.id === currentScreenId);
  if (!currentScreen) return fields;

  if (currentScreen.data) {
    for (const key of Object.keys(currentScreen.data)) {
      fields.push({ ref: `\${data.${key}}`, label: key, source: 'data' });
    }
  }

  const walkForFields = (comps: AnyComp[]) => {
    for (const c of comps) {
      if (c.type === 'Form' && Array.isArray(c.children)) walkForFields(c.children as AnyComp[]);
      const name = c.name as string | undefined;
      if (!name) continue;
      const isInput = ['TextInput', 'TextArea', 'Dropdown', 'RadioButtonsGroup', 'CheckboxGroup', 'DatePicker', 'CalendarPicker', 'ChipsSelector', 'OptIn'].includes(String(c.type));
      if (!isInput) continue;
      const options = Array.isArray(c['data-source']) ? (c['data-source'] as { id: string; title: string }[]) : undefined;
      fields.push({ ref: `\${form.${name}}`, label: name, source: 'form', options });
    }
  };
  walkForFields(currentScreen.layout.children);

  for (const s of allScreens) {
    if (s.id === currentScreenId) continue;
    const walkOther = (comps: AnyComp[]) => {
      for (const c of comps) {
        if (c.type === 'Form' && Array.isArray(c.children)) walkOther(c.children as AnyComp[]);
        const name = c.name as string | undefined;
        if (!name) continue;
        const isInput = ['TextInput', 'TextArea', 'Dropdown', 'RadioButtonsGroup', 'CheckboxGroup', 'DatePicker', 'CalendarPicker', 'ChipsSelector', 'OptIn'].includes(String(c.type));
        if (isInput) {
          const options = Array.isArray(c['data-source']) ? (c['data-source'] as { id: string; title: string }[]) : undefined;
          fields.push({ ref: `\${screen.${s.id}.form.${name}}`, label: `${s.id} → ${name}`, source: 'form', options });
        }
      }
    };
    walkOther(s.layout.children);
  }

  return fields;
}

const IF_OPERATORS = [
  { value: '==', label: 'es igual a' },
  { value: '!=', label: 'es diferente a' },
  { value: '>', label: 'mayor que' },
  { value: '>=', label: 'mayor o igual a' },
  { value: '<', label: 'menor que' },
  { value: '<=', label: 'menor o igual a' },
];

function parseCondition(cond: string): { field: string; op: string; value: string } {
  for (const op of ['==', '!=', '>=', '<=', '>', '<']) {
    const parts = cond.split(op).map((s) => s.trim());
    if (parts.length === 2) return { field: parts[0], op, value: parts[1].replace(/^"|"$/g, '') };
  }
  return { field: cond, op: '==', value: '' };
}

function buildCondition(field: string, op: string, value: string): string {
  if (!field) return '';
  const isNum = !isNaN(Number(value)) && value.trim() !== '';
  return `${field} ${op} ${isNum ? value : `"${value}"`}`;
}

function FieldSelector({ value, onChange, fields }: { value: string; onChange: (v: string) => void; fields: AvailableField[] }) {
  if (fields.length === 0) {
    return (
      <div>
        <input className="input" value={value} onChange={(e) => onChange(e.target.value)} style={{ width: '100%', fontSize: 12 }} placeholder="Ej: ${form.tipo}" />
        <div style={{ fontSize: 11, color: 'var(--fg2)', marginTop: 2 }}>No hay campos en esta pantalla. Agrega inputs o datos primero.</div>
      </div>
    );
  }
  return (
    <div>
      <select className="input" value={value} onChange={(e) => onChange(e.target.value)} style={{ width: '100%', fontSize: 12 }}>
        <option value="">— Seleccionar campo —</option>
        {fields.filter((f) => f.source === 'form').length > 0 && (
          <optgroup label="Campos del formulario (esta pantalla)">
            {fields.filter((f) => f.source === 'form' && !f.ref.includes('screen.')).map((f) => (
              <option key={f.ref} value={f.ref}>{f.label}</option>
            ))}
          </optgroup>
        )}
        {fields.filter((f) => f.source === 'data').length > 0 && (
          <optgroup label="Datos recibidos">
            {fields.filter((f) => f.source === 'data').map((f) => (
              <option key={f.ref} value={f.ref}>{f.label}</option>
            ))}
          </optgroup>
        )}
        {fields.filter((f) => f.ref.includes('screen.')).length > 0 && (
          <optgroup label="Campos de otras pantallas">
            {fields.filter((f) => f.ref.includes('screen.')).map((f) => (
              <option key={f.ref} value={f.ref}>{f.label}</option>
            ))}
          </optgroup>
        )}
      </select>
      {value && !fields.some((f) => f.ref === value) && (
        <div style={{ fontSize: 11, color: 'var(--fg2)', marginTop: 2 }}>Campo personalizado: {value}</div>
      )}
    </div>
  );
}

function IfEditor({ comp, onChange, availableFields }: { comp: AnyComp; onChange: (patch: Record<string, unknown>) => void; availableFields: AvailableField[] }) {
  const parsed = parseCondition(String(comp.condition || ''));
  const thenComps = Array.isArray(comp.then) ? comp.then as AnyComp[] : [];
  const elseComps = Array.isArray(comp.else) ? comp.else as AnyComp[] : [];

  const selectedField = availableFields.find((f) => f.ref === parsed.field);
  const valueOptions = selectedField?.options;

  const updateCondition = (patch: Partial<typeof parsed>) => {
    const next = { ...parsed, ...patch };
    onChange({ condition: buildCondition(next.field, next.op, next.value) });
  };

  const addToThen = (type: string) => {
    const entry = COMPONENT_CATALOG.find((c) => c.type === type);
    if (entry) onChange({ then: [...thenComps, entry.defaults()] });
  };
  const addToElse = (type: string) => {
    const entry = COMPONENT_CATALOG.find((c) => c.type === type);
    if (entry) onChange({ else: [...elseComps, entry.defaults()] });
  };
  const updateInThen = (idx: number, patch: Record<string, unknown>) => {
    onChange({ then: thenComps.map((c, i) => i === idx ? { ...c, ...patch } : c) });
  };
  const updateInElse = (idx: number, patch: Record<string, unknown>) => {
    onChange({ else: elseComps.map((c, i) => i === idx ? { ...c, ...patch } : c) });
  };
  const removeFromThen = (idx: number) => onChange({ then: thenComps.filter((_, i) => i !== idx) });
  const removeFromElse = (idx: number) => onChange({ else: elseComps.filter((_, i) => i !== idx) });

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <PropField label="Cuando este campo..." required>
        <FieldSelector value={parsed.field} onChange={(v) => updateCondition({ field: v })} fields={availableFields} />
      </PropField>
      <select className="input" value={parsed.op} onChange={(e) => updateCondition({ op: e.target.value })} style={{ width: '100%', fontSize: 12 }}>
        {IF_OPERATORS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      <PropField label="Sea igual a este valor">
        {valueOptions && valueOptions.length > 0 ? (
          <select className="input" value={parsed.value} onChange={(e) => updateCondition({ value: e.target.value })} style={{ width: '100%', fontSize: 12 }}>
            <option value="">— Seleccionar valor —</option>
            {valueOptions.map((o) => <option key={o.id} value={o.id}>{o.title}</option>)}
          </select>
        ) : (
          <input className="input" value={parsed.value} onChange={(e) => updateCondition({ value: e.target.value })} style={{ width: '100%', fontSize: 12 }} placeholder="Escribe el valor" />
        )}
      </PropField>

      <BranchEditor label="Entonces mostrar:" items={thenComps} onRemove={removeFromThen} onAdd={addToThen} onUpdate={updateInThen} color="#2e7d32" />
      <BranchEditor label="Sino mostrar:" items={elseComps} onRemove={removeFromElse} onAdd={addToElse} onUpdate={updateInElse} color="#c62828" />
    </div>
  );
}

function SwitchEditor({ comp, onChange, availableFields }: { comp: AnyComp; onChange: (patch: Record<string, unknown>) => void; availableFields: AvailableField[] }) {
  const cases = (comp.cases && typeof comp.cases === 'object') ? comp.cases as Record<string, AnyComp[]> : {};
  const caseEntries = Object.entries(cases);

  const selectedField = availableFields.find((f) => f.ref === String(comp.value || ''));
  const valueOptions = selectedField?.options;

  const updateCases = (newCases: Record<string, AnyComp[]>) => onChange({ cases: newCases });

  const addCase = () => {
    const key = valueOptions && valueOptions.length > 0
      ? valueOptions.find((o) => !cases[o.id])?.id || `caso_${caseEntries.length + 1}`
      : `caso_${caseEntries.length + 1}`;
    updateCases({ ...cases, [key]: [{ type: 'TextBody', text: `Contenido para "${key}"` }] });
  };

  const removeCase = (key: string) => {
    const next = { ...cases };
    delete next[key];
    updateCases(next);
  };

  const renameCase = (oldKey: string, newKey: string) => {
    const next: Record<string, AnyComp[]> = {};
    for (const [k, v] of Object.entries(cases)) next[k === oldKey ? newKey : k] = v;
    updateCases(next);
  };

  const addToCase = (key: string, type: string) => {
    const entry = COMPONENT_CATALOG.find((c) => c.type === type);
    if (!entry) return;
    updateCases({ ...cases, [key]: [...(cases[key] || []), entry.defaults()] });
  };

  const removeFromCase = (key: string, idx: number) => {
    updateCases({ ...cases, [key]: cases[key].filter((_, i) => i !== idx) });
  };

  const updateInCase = (key: string, idx: number, patch: Record<string, unknown>) => {
    updateCases({ ...cases, [key]: cases[key].map((c, i) => i === idx ? { ...c, ...patch } : c) });
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <PropField label="Según el valor de este campo" required>
        <FieldSelector value={String(comp.value || '')} onChange={(v) => onChange({ value: v })} fields={availableFields} />
      </PropField>

      <div style={{ fontSize: 12, fontWeight: 600 }}>Casos</div>
      {caseEntries.map(([key, items]) => (
        <div key={key} style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 8 }}>
          <div style={{ display: 'flex', gap: 4, alignItems: 'center', marginBottom: 6 }}>
            <span style={{ fontSize: 11, color: 'var(--fg2)', whiteSpace: 'nowrap' }}>Cuando vale</span>
            {valueOptions && valueOptions.length > 0 ? (
              <select className="input" value={key} onChange={(e) => renameCase(key, e.target.value)} style={{ flex: 1, fontSize: 12, fontWeight: 600 }}>
                {valueOptions.map((o) => <option key={o.id} value={o.id}>{o.title} ({o.id})</option>)}
                {!valueOptions.some((o) => o.id === key) && <option value={key}>{key}</option>}
              </select>
            ) : (
              <input className="input" value={key} onChange={(e) => renameCase(key, e.target.value.replace(/\s/g, '_'))} style={{ flex: 1, fontSize: 12, fontWeight: 600 }} />
            )}
            <button className="btn" onClick={() => removeCase(key)} style={{ padding: '2px 6px', fontSize: 10, color: 'var(--bad)' }}>×</button>
          </div>
          <BranchEditor label="" items={items as AnyComp[]} onRemove={(idx) => removeFromCase(key, idx)} onAdd={(type) => addToCase(key, type)} onUpdate={(idx, patch) => updateInCase(key, idx, patch)} color="#1565c0" />
        </div>
      ))}
      <button className="btn" onClick={addCase} style={{ fontSize: 12, padding: '4px 10px' }}>+ Agregar caso</button>
    </div>
  );
}

function BranchEditor({ label, items, onRemove, onAdd, onUpdate, color }: {
  label: string;
  items: AnyComp[];
  onRemove: (idx: number) => void;
  onAdd: (type: string) => void;
  onUpdate: (idx: number, patch: Record<string, unknown>) => void;
  color: string;
}) {
  const [adding, setAdding] = useState(false);
  const [editingIdx, setEditingIdx] = useState<number | null>(null);
  const simpleTypes = ['TextHeading', 'TextSubheading', 'TextBody', 'TextCaption', 'TextInput', 'TextArea', 'Dropdown', 'RadioButtonsGroup', 'CheckboxGroup', 'Footer', 'Image'];

  return (
    <div style={{ borderLeft: `3px solid ${color}`, paddingLeft: 10 }}>
      {label && <div style={{ fontSize: 12, fontWeight: 600, color, marginBottom: 4 }}>{label}</div>}
      {items.length === 0 && <div style={{ fontSize: 11, color: 'var(--fg2)', padding: '2px 0' }}>Sin componentes</div>}
      {items.map((item, i) => {
        const catEntry = COMPONENT_CATALOG.find((c) => c.type === item.type);
        const isEditing = editingIdx === i;
        return (
          <div key={i} style={{ marginBottom: 4 }}>
            <div
              onClick={() => setEditingIdx(isEditing ? null : i)}
              style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '4px 6px', fontSize: 12, borderRadius: 4, cursor: 'pointer', background: isEditing ? 'var(--bg2)' : 'transparent', border: isEditing ? '1px solid var(--border)' : '1px solid transparent' }}
            >
              <span>{catEntry?.icon || '?'}</span>
              <span style={{ flex: 1, fontWeight: 500 }}>{catEntry?.label || String(item.type)}</span>
              <span style={{ fontSize: 11, color: 'var(--fg2)', maxWidth: 100, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{compLabel(item)}</span>
              <button className="btn" onClick={(e) => { e.stopPropagation(); onRemove(i); if (editingIdx === i) setEditingIdx(null); }} style={{ padding: '1px 4px', fontSize: 10, color: 'var(--bad)' }}>×</button>
            </div>
            {isEditing && (
              <div style={{ padding: '6px 8px', marginTop: 2, borderRadius: 6, background: 'var(--bg2)', border: '1px solid var(--border)' }}>
                <InlineCompEditor comp={item} onChange={(patch) => onUpdate(i, patch)} />
              </div>
            )}
          </div>
        );
      })}
      {adding ? (
        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 4 }}>
          {simpleTypes.map((t) => {
            const entry = COMPONENT_CATALOG.find((c) => c.type === t);
            return (
              <button key={t} className="btn" onClick={() => { onAdd(t); setAdding(false); }} style={{ fontSize: 11, padding: '3px 6px' }}>
                {entry?.icon} {entry?.label || t}
              </button>
            );
          })}
          <button className="btn" onClick={() => setAdding(false)} style={{ fontSize: 11, padding: '3px 6px', color: 'var(--fg2)' }}>Cancelar</button>
        </div>
      ) : (
        <button className="btn" onClick={() => setAdding(true)} style={{ fontSize: 11, padding: '3px 8px', marginTop: 4 }}>+ Componente</button>
      )}
    </div>
  );
}

function InlineCompEditor({ comp, onChange }: { comp: AnyComp; onChange: (patch: Record<string, unknown>) => void }) {
  const type = String(comp.type);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12 }}>
      {/* Text */}
      {['TextHeading', 'TextSubheading', 'TextBody', 'TextCaption'].includes(type) && (
        <div>
          <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 2 }}>Texto</div>
          {type === 'TextBody' ? (
            <textarea className="input" value={String(comp.text || '')} onChange={(e) => onChange({ text: e.target.value })} style={{ width: '100%', minHeight: 50, fontSize: 12 }} />
          ) : (
            <input className="input" value={String(comp.text || '')} onChange={(e) => onChange({ text: e.target.value })} style={{ width: '100%', fontSize: 12 }} />
          )}
        </div>
      )}

      {/* Label */}
      {['TextInput', 'TextArea', 'Dropdown', 'RadioButtonsGroup', 'CheckboxGroup', 'Footer'].includes(type) && (
        <div>
          <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 2 }}>Etiqueta</div>
          <input className="input" value={String(comp.label || '')} onChange={(e) => onChange({ label: e.target.value })} style={{ width: '100%', fontSize: 12 }} />
        </div>
      )}

      {/* Name */}
      {['TextInput', 'TextArea', 'Dropdown', 'RadioButtonsGroup', 'CheckboxGroup'].includes(type) && (
        <div>
          <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 2 }}>Nombre del campo</div>
          <input className="input" value={String(comp.name || '')} onChange={(e) => onChange({ name: e.target.value.replace(/\s/g, '_') })} style={{ width: '100%', fontSize: 12 }} />
        </div>
      )}

      {/* Data source inline */}
      {['Dropdown', 'RadioButtonsGroup', 'CheckboxGroup'].includes(type) && (
        <DataSourceEditor
          items={(Array.isArray(comp['data-source']) ? comp['data-source'] : []) as DataSourceItem[]}
          onChange={(items) => onChange({ 'data-source': items })}
          label="Opciones"
        />
      )}

      {/* TextInput type */}
      {type === 'TextInput' && (
        <div>
          <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 2 }}>Tipo</div>
          <select className="input" value={String(comp['input-type'] || 'text')} onChange={(e) => onChange({ 'input-type': e.target.value })} style={{ width: '100%', fontSize: 12 }}>
            {['text', 'number', 'email', 'password', 'phone'].map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </div>
      )}

      {/* Image */}
      {type === 'Image' && (
        <div>
          <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 2 }}>Alt text</div>
          <input className="input" value={String(comp['alt-text'] || '')} onChange={(e) => onChange({ 'alt-text': e.target.value })} style={{ width: '100%', fontSize: 12 }} />
        </div>
      )}
    </div>
  );
}

function ImageCarouselEditor({ images, onChange }: { images: { src: string; 'alt-text': string }[]; onChange: (imgs: { src: string; 'alt-text': string }[]) => void }) {
  const add = () => { if (images.length < 3) onChange([...images, { src: '', 'alt-text': `Imagen ${images.length + 1}` }]); };
  const remove = (idx: number) => onChange(images.filter((_, i) => i !== idx));
  const update = (idx: number, patch: Partial<{ src: string; 'alt-text': string }>) => onChange(images.map((img, i) => i === idx ? { ...img, ...patch } : img));

  return (
    <div>
      <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 4 }}>Imágenes (máx 3)</div>
      {images.map((img, i) => (
        <div key={i} style={{ border: '1px solid var(--border)', borderRadius: 6, padding: 6, marginBottom: 4 }}>
          <div style={{ display: 'flex', gap: 4, alignItems: 'center', marginBottom: 3 }}>
            <input className="input" value={img['alt-text']} onChange={(e) => update(i, { 'alt-text': e.target.value })} style={{ flex: 1, fontSize: 11 }} placeholder="Alt text" />
            <button className="btn" onClick={() => remove(i)} style={{ padding: '2px 4px', fontSize: 10, color: 'var(--bad)' }}>×</button>
          </div>
          <textarea className="input" value={img.src} onChange={(e) => update(i, { src: e.target.value })} style={{ width: '100%', fontSize: 10, fontFamily: 'monospace', minHeight: 30 }} placeholder="data:image/png;base64,..." />
        </div>
      ))}
      {images.length < 3 && <button className="btn" onClick={add} style={{ fontSize: 11, padding: '3px 8px' }}>+ Imagen</button>}
    </div>
  );
}

/* === Routing Rules Panel === */

const ROUTING_OPERATORS = [
  { value: '==', label: 'es igual a' },
  { value: '!=', label: 'es diferente a' },
  { value: '>', label: 'mayor que' },
  { value: '>=', label: 'mayor o igual' },
  { value: '<', label: 'menor que' },
  { value: '<=', label: 'menor o igual' },
  { value: 'contains', label: 'contiene' },
  { value: 'not_contains', label: 'no contiene' },
  { value: 'starts_with', label: 'empieza con' },
  { value: 'is_empty', label: 'está vacío' },
  { value: 'is_not_empty', label: 'no está vacío' },
];

function collectAllFields(screens: FlowScreen[]): { name: string; screen: string; type: string; options?: { id: string; title: string }[] }[] {
  const fields: { name: string; screen: string; type: string; options?: { id: string; title: string }[] }[] = [];
  for (const s of screens) {
    const walk = (comps: AnyComp[]) => {
      for (const c of comps) {
        if (c.type === 'Form' && Array.isArray(c.children)) walk(c.children as AnyComp[]);
        const name = c.name as string | undefined;
        if (!name) continue;
        const isInput = ['TextInput', 'TextArea', 'Dropdown', 'RadioButtonsGroup', 'CheckboxGroup', 'DatePicker', 'CalendarPicker', 'ChipsSelector', 'OptIn'].includes(String(c.type));
        if (isInput) {
          const options = Array.isArray(c['data-source']) ? (c['data-source'] as { id: string; title: string }[]) : undefined;
          fields.push({ name, screen: s.id, type: String(c.type), options });
        }
      }
    };
    walk(s.layout.children);
  }
  return fields;
}

function RoutingRulesPanel({ rules, onChange, screens }: {
  rules: RoutingRule[];
  onChange: (rules: RoutingRule[]) => void;
  screens: FlowScreen[];
}) {
  const allFields = collectAllFields(screens);
  const screenIds = screens.map((s) => s.id);

  const addRule = () => {
    onChange([...rules, {
      id: `rule_${Date.now()}`,
      conditions: [{ field: '', operator: '==', value: '' }],
      logic: 'and',
      target_screen: screenIds[1] || screenIds[0] || '',
      data: {},
    }]);
  };

  const updateRule = (idx: number, patch: Partial<RoutingRule>) => {
    onChange(rules.map((r, i) => i === idx ? { ...r, ...patch } : r));
  };

  const removeRule = (idx: number) => onChange(rules.filter((_, i) => i !== idx));

  const moveRule = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= rules.length) return;
    const arr = [...rules];
    [arr[idx], arr[target]] = [arr[target], arr[idx]];
    onChange(arr);
  };

  return (
    <div style={{ marginTop: 20, borderTop: '2px solid var(--accent, #075E54)', paddingTop: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
        <div>
          <h4 style={{ margin: 0, fontSize: 15, fontWeight: 600, color: 'var(--accent, #075E54)' }}>🔀 Reglas de enrutamiento dinámico</h4>
          <p style={{ margin: '4px 0 0', fontSize: 12, color: 'var(--fg2)' }}>
            Cuando el usuario envía datos, el servidor evalúa estas reglas en orden y lo lleva a la pantalla que corresponda.
          </p>
        </div>
        <button className="btn p" onClick={addRule} style={{ fontSize: 12, padding: '6px 12px', whiteSpace: 'nowrap' }}>+ Regla</button>
      </div>

      {rules.length === 0 && (
        <div style={{ padding: 20, textAlign: 'center', color: 'var(--fg2)', fontSize: 13, border: '1px dashed var(--border)', borderRadius: 8 }}>
          No hay reglas configuradas. Agrega una para definir a qué pantalla ir según las respuestas del usuario.
        </div>
      )}

      {rules.map((rule, idx) => (
        <RuleCard
          key={rule.id}
          rule={rule}
          index={idx}
          total={rules.length}
          allFields={allFields}
          screenIds={screenIds}
          onUpdate={(patch) => updateRule(idx, patch)}
          onRemove={() => removeRule(idx)}
          onMove={(dir) => moveRule(idx, dir)}
        />
      ))}

      {rules.length > 0 && (
        <div style={{ marginTop: 8, padding: 10, background: 'var(--bg2)', borderRadius: 8, fontSize: 12, color: 'var(--fg2)' }}>
          💡 Las reglas se evalúan de arriba a abajo. La primera que se cumpla decide la pantalla destino.
          Agrega una regla sin condiciones al final como "pantalla por defecto".
        </div>
      )}
    </div>
  );
}

function RuleCard({ rule, index, total, allFields, screenIds, onUpdate, onRemove, onMove }: {
  rule: RoutingRule;
  index: number;
  total: number;
  allFields: { name: string; screen: string; type: string; options?: { id: string; title: string }[] }[];
  screenIds: string[];
  onUpdate: (patch: Partial<RoutingRule>) => void;
  onRemove: () => void;
  onMove: (dir: -1 | 1) => void;
}) {
  const isDefault = rule.conditions.length === 0;

  const addCondition = () => {
    onUpdate({ conditions: [...rule.conditions, { field: '', operator: '==', value: '' }] });
  };

  const updateCondition = (ci: number, patch: Partial<{ field: string; operator: string; value: string }>) => {
    onUpdate({ conditions: rule.conditions.map((c, i) => i === ci ? { ...c, ...patch } : c) });
  };

  const removeCondition = (ci: number) => {
    onUpdate({ conditions: rule.conditions.filter((_, i) => i !== ci) });
  };

  return (
    <div style={{ border: '1px solid var(--border)', borderRadius: 10, padding: 12, marginBottom: 8, background: isDefault ? 'var(--bg2)' : 'var(--bg)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 8 }}>
        <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--fg2)' }}>#{index + 1}</span>
        <span style={{ flex: 1, fontSize: 13, fontWeight: 600 }}>
          {isDefault ? '📌 Por defecto (sin condiciones)' : `Regla: ${rule.conditions.length} condición${rule.conditions.length > 1 ? 'es' : ''}`}
        </span>
        <div style={{ display: 'flex', gap: 2 }}>
          <button className="btn" onClick={() => onMove(-1)} disabled={index === 0} style={{ padding: '2px 6px', fontSize: 10 }}>↑</button>
          <button className="btn" onClick={() => onMove(1)} disabled={index === total - 1} style={{ padding: '2px 6px', fontSize: 10 }}>↓</button>
          <button className="btn" onClick={onRemove} style={{ padding: '2px 6px', fontSize: 10, color: 'var(--bad)' }}>×</button>
        </div>
      </div>

      {/* Conditions */}
      {rule.conditions.length > 0 && (
        <div style={{ marginBottom: 8 }}>
          <div style={{ fontSize: 11, color: 'var(--fg2)', marginBottom: 4 }}>Condiciones:</div>
          {rule.conditions.map((cond, ci) => {
            const selectedField = allFields.find((f) => f.name === cond.field);
            const needsValue = !['is_empty', 'is_not_empty'].includes(cond.operator);
            return (
              <div key={ci} style={{ display: 'flex', gap: 4, marginBottom: 4, alignItems: 'center', flexWrap: 'wrap' }}>
                {ci > 0 && (
                  <select className="input" value={rule.logic} onChange={(e) => onUpdate({ logic: e.target.value as 'and' | 'or' })} style={{ width: 50, fontSize: 11, fontWeight: 600 }}>
                    <option value="and">Y</option>
                    <option value="or">O</option>
                  </select>
                )}
                <select className="input" value={cond.field} onChange={(e) => updateCondition(ci, { field: e.target.value })} style={{ minWidth: 110, fontSize: 12 }}>
                  <option value="">— campo —</option>
                  {allFields.map((f) => (
                    <option key={`${f.screen}.${f.name}`} value={f.name}>
                      {f.name} ({f.screen})
                    </option>
                  ))}
                </select>
                <select className="input" value={cond.operator} onChange={(e) => updateCondition(ci, { operator: e.target.value })} style={{ minWidth: 100, fontSize: 12 }}>
                  {ROUTING_OPERATORS.map((op) => (
                    <option key={op.value} value={op.value}>{op.label}</option>
                  ))}
                </select>
                {needsValue && (
                  selectedField?.options && selectedField.options.length > 0 ? (
                    <select className="input" value={cond.value} onChange={(e) => updateCondition(ci, { value: e.target.value })} style={{ minWidth: 100, fontSize: 12 }}>
                      <option value="">— valor —</option>
                      {selectedField.options.map((o) => (
                        <option key={o.id} value={o.id}>{o.title}</option>
                      ))}
                    </select>
                  ) : (
                    <input className="input" value={cond.value} onChange={(e) => updateCondition(ci, { value: e.target.value })} style={{ minWidth: 80, fontSize: 12 }} placeholder="valor" />
                  )
                )}
                <button className="btn" onClick={() => removeCondition(ci)} style={{ padding: '2px 4px', fontSize: 10, color: 'var(--bad)' }}>×</button>
              </div>
            );
          })}
          <button className="btn" onClick={addCondition} style={{ fontSize: 11, padding: '3px 8px', marginTop: 2 }}>+ Condición</button>
        </div>
      )}

      {/* Target screen */}
      <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
        <span style={{ fontSize: 12, color: 'var(--fg2)', whiteSpace: 'nowrap' }}>→ Ir a pantalla:</span>
        <select className="input" value={rule.target_screen} onChange={(e) => onUpdate({ target_screen: e.target.value })} style={{ flex: 1, fontSize: 12, fontWeight: 600 }}>
          <option value="">— seleccionar —</option>
          {screenIds.map((id) => <option key={id} value={id}>{id}</option>)}
        </select>
        {!isDefault && (
          <button className="btn" onClick={() => onUpdate({ conditions: [] })} style={{ fontSize: 11, padding: '3px 8px', whiteSpace: 'nowrap' }} title="Quitar condiciones para que esta regla sea el default">
            Hacer default
          </button>
        )}
        {isDefault && rule.conditions.length === 0 && (
          <button className="btn" onClick={addCondition} style={{ fontSize: 11, padding: '3px 8px', whiteSpace: 'nowrap' }}>
            + Condición
          </button>
        )}
      </div>
    </div>
  );
}

/* === Helpers === */

function hasTextProp(type: string) { return ['TextHeading', 'TextSubheading', 'TextBody', 'TextCaption', 'RichText', 'EmbeddedLink'].includes(type); }
function hasNameProp(type: string) { return ['TextInput', 'TextArea', 'Dropdown', 'RadioButtonsGroup', 'CheckboxGroup', 'DatePicker', 'CalendarPicker', 'OptIn', 'Form', 'NavigationList', 'PhotoPicker', 'DocumentPicker', 'ChipsSelector'].includes(type); }
function hasLabelProp(type: string) { return ['TextInput', 'TextArea', 'Dropdown', 'RadioButtonsGroup', 'CheckboxGroup', 'DatePicker', 'CalendarPicker', 'OptIn', 'Footer', 'PhotoPicker', 'DocumentPicker', 'NavigationList', 'ChipsSelector'].includes(type); }
function hasDataSource(type: string) { return ['Dropdown', 'RadioButtonsGroup', 'CheckboxGroup', 'ChipsSelector'].includes(type); }

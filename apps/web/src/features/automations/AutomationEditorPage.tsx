import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ReactFlow, Background, Controls, MiniMap,
  applyNodeChanges, applyEdgeChanges,
  type Node, type Edge, type Connection, type OnNodesChange, type OnEdgesChange,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { IconChevronLeft, IconPlay, IconPause } from '../../components/icons';
import { api, ApiError } from '../../lib/api';
import type { User, ConversationFlowDetail, FlowNode as FNode, FlowEdge as FEdge, MessageTemplate, WhatsAppFlow } from '../../lib/types';
import { FlowNodeComponent } from './nodes/FlowNodeComponent';
import { appFrameClass } from '../../lib/useTheme';

const NODE_TYPES = { flowNode: FlowNodeComponent };

const NODE_TYPE_OPTIONS = [
  { type: 'send_text', label: 'Enviar texto', icon: '💬' },
  { type: 'send_buttons', label: 'Enviar botones', icon: '🔘' },
  { type: 'send_list', label: 'Enviar lista', icon: '📋' },
  { type: 'send_flow', label: 'Enviar Flow', icon: '📱' },
  { type: 'send_template', label: 'Enviar plantilla', icon: '📨' },
  { type: 'schedule_appointment', label: 'Agendar cita', icon: '📅' },
  { type: 'wait', label: 'Esperar respuesta', icon: '⏳' },
  { type: 'wait_flow_response', label: 'Esperar resp. Flow', icon: '📲' },
  { type: 'condition', label: 'Condición', icon: '❓' },
  { type: 'delay', label: 'Espera / Delay', icon: '⏱' },
  { type: 'handoff', label: 'Transferir a humano', icon: '🤝' },
  { type: 'end', label: 'Fin', icon: '⏹' },
];

function backendToNodes(nodes: FNode[]): Node[] {
  return nodes.map((n) => ({
    id: n.id,
    type: 'flowNode',
    position: { x: n.position_x, y: n.position_y },
    data: { nodeType: n.type, config: safeParse(n.config_json) },
  }));
}

function backendToEdges(edges: FEdge[]): Edge[] {
  return edges.map((e) => ({
    id: e.id,
    source: e.source_node_id,
    sourceHandle: e.source_handle || undefined,
    target: e.target_node_id,
    animated: true,
    style: { stroke: 'var(--accent)', strokeWidth: 2 },
  }));
}

/** Separa "a, b ,c" en ["a","b","c"]. */
function splitList(text: string): string[] {
  return text.split(',').map((s) => s.trim()).filter(Boolean);
}

/** Campo de lista separada por comas. Guarda el texto tal cual se escribe (así
 * se puede teclear la coma) y entrega al padre la lista ya separada. */
function ListTextInput({ value, onChange, placeholder }: { value: string[]; onChange: (v: string[]) => void; placeholder?: string }) {
  const [text, setText] = useState(value.join(', '));
  useEffect(() => {
    // Solo se re-sincroniza si el valor cambió desde afuera (no al teclear).
    if (splitList(text).join('\u0000') !== value.join('\u0000')) setText(value.join(', '));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value.join('\u0000')]);
  return (
    <input
      value={text}
      onChange={(e) => { setText(e.target.value); onChange(splitList(e.target.value)); }}
      onBlur={() => setText(splitList(text).join(', '))}
      placeholder={placeholder}
      style={{ width: '100%', padding: '6px 8px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 12, marginTop: 4 }}
    />
  );
}

function errText(err: unknown, fallback: string): string {
  return err instanceof ApiError || err instanceof Error ? err.message || fallback : fallback;
}

function safeParse(json: string | null | undefined): Record<string, unknown> {
  if (!json) return {};
  try { return JSON.parse(json); } catch { return {}; }
}

export function AutomationEditorPage({ flowId, user, onBack }: {
  flowId: string;
  user: User;
  onBack: () => void;
}) {
  const [flow, setFlow] = useState<ConversationFlowDetail | null>(null);
  const [nodes, setNodes] = useState<Node[]>([]);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [saving, setSaving] = useState(false);
  const [selectedNode, setSelectedNode] = useState<Node | null>(null);
  const [configDraft, setConfigDraft] = useState<Record<string, unknown>>({});
  const [waFlows, setWaFlows] = useState<WhatsAppFlow[]>([]);
  const [triggerType, setTriggerType] = useState('');
  const [triggerConfig, setTriggerConfig] = useState<Record<string, unknown>>({});
  const [templates, setTemplates] = useState<MessageTemplate[]>([]);
  const [notice, setNotice] = useState<{ kind: 'ok' | 'bad'; text: string } | null>(null);
  const [loadError, setLoadError] = useState('');

  useEffect(() => {
    api.get<ConversationFlowDetail>(`/api/automations/${flowId}`).then((data) => {
      setFlow(data);
      setNodes(backendToNodes(data.nodes));
      setEdges(backendToEdges(data.edges));
      setTriggerType(data.trigger_type || '');
      setTriggerConfig(safeParse(data.trigger_config_json));
    }).catch((err) => setLoadError(errText(err, 'No se pudo cargar la automatización')));
    api.get<WhatsAppFlow[]>('/api/wa-flows').then(setWaFlows).catch(() => {});
    api.get<MessageTemplate[]>('/api/templates?approved_only=true').then(setTemplates).catch(() => {});
  }, [flowId]);

  const onNodesChange: OnNodesChange = useCallback(
    (changes) => setNodes((nds) => applyNodeChanges(changes, nds)),
    [],
  );

  const onEdgesChange: OnEdgesChange = useCallback(
    (changes) => setEdges((eds) => applyEdgeChanges(changes, eds)),
    [],
  );

  const onConnect = useCallback(
    (conn: Connection) => {
      if (!conn.source || !conn.target) return;
      const newEdge: Edge = {
        id: `e-${conn.source}-${conn.sourceHandle || 'default'}-${conn.target}-${Date.now()}`,
        source: conn.source,
        target: conn.target,
        sourceHandle: conn.sourceHandle ?? undefined,
        targetHandle: conn.targetHandle ?? undefined,
        animated: true,
        style: { stroke: 'var(--accent)', strokeWidth: 2 },
      };
      // No repetir la misma conexión (mismo origen, misma salida, mismo destino).
      setEdges((eds) => eds.some((e) =>
        e.source === newEdge.source
        && (e.sourceHandle || 'default') === (newEdge.sourceHandle || 'default')
        && e.target === newEdge.target,
      ) ? eds : [...eds, newEdge]);
    },
    [],
  );

  const onNodeClick = useCallback((_: React.MouseEvent, node: Node) => {
    setSelectedNode(node);
    setConfigDraft(node.data.config as Record<string, unknown>);
  }, []);

  const addNode = (type: string) => {
    const id = `new-${Date.now()}`;
    const newNode: Node = {
      id,
      type: 'flowNode',
      position: { x: 250, y: (nodes.length + 1) * 120 },
      data: { nodeType: type, config: {} },
    };
    setNodes((nds) => [...nds, newNode]);
  };

  const deleteNode = (id: string) => {
    setNodes((nds) => nds.filter((n) => n.id !== id));
    setEdges((eds) => eds.filter((e) => e.source !== id && e.target !== id));
    if (selectedNode?.id === id) setSelectedNode(null);
  };

  const updateNodeConfig = () => {
    if (!selectedNode) return;
    setNodes((nds) => nds.map((n) =>
      n.id === selectedNode.id ? { ...n, data: { ...n.data, config: configDraft } } : n,
    ));
    setSelectedNode(null);
  };

  const handleSave = async () => {
    if (!flow) return;
    setSaving(true);
    setNotice(null);
    try {
      await api.put(`/api/automations/${flowId}`, {
        trigger_type: triggerType || null,
        trigger_config_json: Object.keys(triggerConfig).length > 0 ? JSON.stringify(triggerConfig) : null,
      });
      const payload = {
        nodes: nodes.map((n) => ({
          id: n.id,
          type: (n.data as { nodeType: string }).nodeType,
          config_json: JSON.stringify((n.data as { config: unknown }).config || {}),
          position_x: n.position?.x ?? 0,
          position_y: n.position?.y ?? 0,
        })),
        edges: edges.map((e) => ({
          source_node_id: e.source,
          source_handle: e.sourceHandle || null,
          target_node_id: e.target,
        })),
      };
      const saved = await api.put<ConversationFlowDetail>(`/api/automations/${flowId}/canvas`, payload);
      setFlow(saved);
      setNodes(backendToNodes(saved.nodes));
      setEdges(backendToEdges(saved.edges));
      setNotice({ kind: 'ok', text: 'Cambios guardados.' });
    } catch (err) {
      setNotice({ kind: 'bad', text: `No se pudo guardar: ${errText(err, 'error desconocido')}` });
    }
    setSaving(false);
  };

  const handleToggle = async () => {
    if (!flow) return;
    const action = flow.status === 'active' ? 'deactivate' : 'activate';
    setNotice(null);
    try {
      const updated = await api.post<ConversationFlowDetail>(`/api/automations/${flowId}/${action}`, {});
      setFlow((f) => f ? { ...f, status: updated.status } : f);
      setNotice({ kind: 'ok', text: action === 'activate' ? 'Automatización activada.' : 'Automatización pausada.' });
    } catch (err) {
      const verb = action === 'activate' ? 'activar' : 'pausar';
      setNotice({ kind: 'bad', text: `No se pudo ${verb}: ${errText(err, 'error desconocido')}` });
    }
  };

  const nodeTypes = useMemo(() => NODE_TYPES, []);

  if (!flow) return <div style={{ padding: 32 }}>{loadError || 'Cargando...'}</div>;

  const statusLabel: Record<string, string> = { draft: 'Borrador', active: 'Activo', paused: 'Pausado' };
  const statusColor: Record<string, string> = { draft: 'var(--mu)', active: 'var(--ok)', paused: 'var(--bad)' };

  return (
    <div className={appFrameClass()} style={{ display: 'flex', flexDirection: 'column', height: '100dvh', background: 'var(--bg)' }}>
      {/* Header */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12, padding: '8px 16px',
        borderBottom: '1px solid var(--border)', background: 'var(--bg2)', flexShrink: 0,
      }}>
        <button onClick={onBack} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg)', display: 'flex' }}>
          <IconChevronLeft size={20} />
        </button>
        <h2 style={{ fontSize: 16, fontWeight: 600, flex: 1 }}>{flow.name}</h2>
        <span style={{ fontSize: 13, color: statusColor[flow.status] || 'var(--fg2)' }}>{statusLabel[flow.status] || flow.status}</span>
        <button onClick={handleToggle} className="btn" style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 13 }}>
          {flow.status === 'active' ? <><IconPause size={14} /> Pausar</> : <><IconPlay size={14} /> Activar</>}
        </button>
        <button onClick={handleSave} className="btn p" disabled={saving} style={{ fontSize: 13 }}>
          {saving ? 'Guardando...' : 'Guardar'}
        </button>
      </div>

      {notice && (
        <div role={notice.kind === 'bad' ? 'alert' : 'status'} style={{ padding: '8px 16px', fontSize: 13, background: notice.kind === 'ok' ? '#e8f5e9' : '#fce4ec', borderBottom: '1px solid var(--border)', display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ flex: 1, color: notice.kind === 'ok' ? '#2e7d32' : '#c62828' }}>{notice.kind === 'ok' ? '✓' : '✗'} {notice.text}</span>
          <button onClick={() => setNotice(null)} aria-label="Cerrar aviso" style={{ background: 'none', border: 'none', cursor: 'pointer', fontWeight: 700, color: notice.kind === 'ok' ? '#2e7d32' : '#c62828', fontSize: 14 }}>×</button>
        </div>
      )}

      <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
        {/* Left: Node palette */}
        <div style={{
          width: 200, borderRight: '1px solid var(--border)', overflowY: 'auto', padding: 12,
          display: 'flex', flexDirection: 'column', gap: 6, flexShrink: 0,
        }}>
          <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4, color: 'var(--fg2)' }}>Trigger</div>
          <select
            value={triggerType}
            onChange={(e) => { setTriggerType(e.target.value); setTriggerConfig({}); }}
            style={{ width: '100%', padding: '6px 8px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }}
          >
            <option value="">Sin trigger</option>
            <option value="keyword">Palabra clave</option>
            <option value="new_conversation">Conversación nueva</option>
            <option value="ad_referral">Anuncio de Meta</option>
            <option value="always">Siempre</option>
          </select>
          {triggerType === 'keyword' && (
            <>
              <ListTextInput
                value={(triggerConfig.keywords as string[]) || []}
                onChange={(v) => setTriggerConfig({ keywords: v })}
                placeholder="precio, info, catálogo"
              />
              <p style={{ fontSize: 10, color: 'var(--fg2)', marginTop: 2 }}>Separa las palabras con comas.</p>
            </>
          )}
          {triggerType === 'ad_referral' && (
            <>
              <ListTextInput
                value={(triggerConfig.ad_ids as string[]) || []}
                onChange={(v) => setTriggerConfig({ ad_ids: v })}
                placeholder="ID anuncio (vacío = todos)"
              />
              <p style={{ fontSize: 10, color: 'var(--fg2)', marginTop: 2 }}>Separa IDs con comas. Vacío = cualquier anuncio.</p>
            </>
          )}
          <div style={{ borderTop: '1px solid var(--border)', marginTop: 8, paddingTop: 8 }} />
          <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4, color: 'var(--fg2)' }}>Agregar nodo</div>
          {NODE_TYPE_OPTIONS.map((opt) => (
            <button
              key={opt.type}
              onClick={() => addNode(opt.type)}
              style={{
                padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border)',
                background: 'var(--bg)', cursor: 'pointer', fontSize: 13, textAlign: 'left', color: 'var(--fg)',
              }}
            >
              {opt.label}
            </button>
          ))}
        </div>

        {/* Center: Canvas */}
        <div style={{ flex: 1 }}>
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={onConnect}
            onNodeClick={onNodeClick}
            nodeTypes={nodeTypes}
            fitView
            deleteKeyCode="Delete"
            colorMode={appFrameClass().includes('dk') ? 'dark' : 'light'}
            style={{ background: 'var(--bg)' }}
          >
            <Background />
            <Controls />
            <MiniMap />
          </ReactFlow>
        </div>

        {/* Right: Config panel */}
        {selectedNode && (
          <div style={{
            width: 280, borderLeft: '1px solid var(--border)', overflowY: 'auto', padding: 16,
            display: 'flex', flexDirection: 'column', gap: 12, flexShrink: 0,
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h3 style={{ fontSize: 15, fontWeight: 600 }}>Configuración</h3>
              <button onClick={() => setSelectedNode(null)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg2)', fontSize: 18 }}>×</button>
            </div>
            <div style={{ fontSize: 13, color: 'var(--fg2)' }}>
              Tipo: <strong>{NODE_TYPE_OPTIONS.find((o) => o.type === (selectedNode.data as { nodeType: string }).nodeType)?.label ?? (selectedNode.data as { nodeType: string }).nodeType}</strong>
            </div>

            <NodeConfigEditor
              nodeType={(selectedNode.data as { nodeType: string }).nodeType}
              config={configDraft}
              onChange={setConfigDraft}
              waFlows={waFlows}
              templates={templates}
            />

            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn p" onClick={updateNodeConfig} style={{ flex: 1, fontSize: 13 }}>Aplicar</button>
              <button
                onClick={() => deleteNode(selectedNode.id)}
                style={{ padding: '6px 12px', borderRadius: 8, border: '1px solid var(--bad)', background: 'none', color: 'var(--bad)', cursor: 'pointer', fontSize: 13 }}
              >
                Eliminar
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}


const TIMEOUT_HINT = (
  <div style={{ padding: 8, background: 'var(--bg2)', borderRadius: 8, fontSize: 12, color: 'var(--fg2)' }}>
    ⏰ Si el cliente no responde a tiempo, la automatización sigue por la salida <b style={{ color: '#f59e0b' }}>naranja (derecha, «Sin respuesta»)</b>. Si no la conectas, termina ahí.
  </div>
);

function NodeConfigEditor({ nodeType, config, onChange, waFlows, templates }: {
  nodeType: string;
  config: Record<string, unknown>;
  onChange: (c: Record<string, unknown>) => void;
  waFlows: WhatsAppFlow[];
  templates: MessageTemplate[];
}) {
  const set = (key: string, val: unknown) => onChange({ ...config, [key]: val });

  if (nodeType === 'send_list') {
    return <SendListEditor config={config} onChange={onChange} />;
  }

  if (nodeType === 'send_template') {
    return <SendTemplateEditor config={config} onChange={onChange} templates={templates} />;
  }

  if (nodeType === 'send_text') {
    return (
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Texto del mensaje</label>
        <textarea
          value={(config.text as string) || ''}
          onChange={(e) => set('text', e.target.value)}
          rows={4}
          style={{ width: '100%', padding: 8, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', resize: 'vertical', fontSize: 13 }}
          placeholder="Hola {{nombre}}, bienvenido..."
        />
        <p style={{ fontSize: 11, color: 'var(--fg2)', marginTop: 4 }}>Usa {'{{variable}}'} para valores dinámicos</p>
      </div>
    );
  }

  if (nodeType === 'send_buttons') {
    const buttons = (config.buttons as Array<{ id: string; title: string }>) || [];
    return (
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Texto</label>
        <textarea value={(config.text as string) || ''} onChange={(e) => set('text', e.target.value)} rows={2} style={{ width: '100%', padding: 8, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }} />
        <label style={{ fontSize: 13, display: 'block', marginTop: 8, marginBottom: 4 }}>Botones (máx 3)</label>
        {buttons.map((btn, i) => (
          <div key={i} style={{ display: 'flex', gap: 4, marginBottom: 4 }}>
            <input value={btn.title} onChange={(e) => {
              const nb = [...buttons]; nb[i] = { ...btn, title: e.target.value }; set('buttons', nb);
            }} placeholder="Título" style={{ flex: 1, padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 12 }} />
            <button onClick={() => { const nb = buttons.filter((_, j) => j !== i); set('buttons', nb); }} style={{ background: 'none', border: 'none', color: 'var(--bad)', cursor: 'pointer' }}>×</button>
          </div>
        ))}
        {buttons.length < 3 && (
          <button onClick={() => set('buttons', [...buttons, { id: `btn_${buttons.length + 1}`, title: '' }])} style={{ fontSize: 12, color: 'var(--accent)', background: 'none', border: 'none', cursor: 'pointer' }}>+ Agregar botón</button>
        )}
        <label style={{ fontSize: 13, display: 'block', marginTop: 8, marginBottom: 4 }}>Tiempo límite para responder (minutos)</label>
        <input type="number" min={1} value={(config.timeout_minutes as number) || 60} onChange={(e) => set('timeout_minutes', parseInt(e.target.value) || 60)} style={{ width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13, marginBottom: 8 }} />
        {TIMEOUT_HINT}
      </div>
    );
  }

  if (nodeType === 'condition') {
    const AVAILABLE_VARIABLES = [
      { group: 'Respuesta del usuario', items: [
        { value: 'last_input', label: 'Último mensaje de texto', desc: 'Lo que el usuario escribió' },
        { value: 'last_button', label: 'Último botón presionado', desc: 'ID del botón que eligió' },
        { value: 'last_list_id', label: 'Opción elegida en la lista', desc: 'ID de la fila que eligió' },
        { value: 'timed_out', label: 'No respondió a tiempo', desc: 'True si venció el tiempo límite' },
      ]},
      { group: 'Respuesta de Flow (formulario)', items: [
        { value: 'flow_tipo', label: 'Campo "tipo" del flow', desc: 'Ej: compra, alquiler' },
        { value: 'flow_nombre', label: 'Campo "nombre" del flow', desc: '' },
        { value: 'flow_telefono', label: 'Campo "telefono" del flow', desc: '' },
        { value: 'flow_email', label: 'Campo "email" del flow', desc: '' },
        { value: 'flow_intencion', label: 'Campo "intencion" del flow', desc: '' },
      ]},
    ];

    const currentVar = (config.variable as string) || '';
    const isCustom = currentVar !== '' && !AVAILABLE_VARIABLES.some((g) => g.items.some((i) => i.value === currentVar));

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4, fontWeight: 600 }}>¿Qué dato evaluar?</label>
          <select value={isCustom ? '__custom__' : currentVar} onChange={(e) => {
            if (e.target.value === '__custom__') set('variable', currentVar || '');
            else set('variable', e.target.value);
          }} style={{ width: '100%', padding: 8, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }}>
            <option value="">— Seleccionar —</option>
            {AVAILABLE_VARIABLES.map((g) => (
              <optgroup key={g.group} label={g.group}>
                {g.items.map((item) => (
                  <option key={item.value} value={item.value}>{item.label}</option>
                ))}
              </optgroup>
            ))}
            <option value="__custom__">✏️ Escribir nombre personalizado</option>
          </select>
          {isCustom && (
            <input value={currentVar} onChange={(e) => set('variable', e.target.value)} placeholder="nombre_de_variable" style={{ width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 12, marginTop: 4 }} />
          )}
          <p style={{ fontSize: 11, color: 'var(--fg2)', marginTop: 4 }}>
            {currentVar === 'last_input' && 'El texto que el usuario escribió en su último mensaje.'}
            {currentVar === 'last_button' && 'El ID del botón que el usuario presionó (ej: btn_1).'}
            {currentVar === 'last_list_id' && 'El ID de la fila de la lista que eligió (ej: row_1_2).'}
            {currentVar === 'timed_out' && 'Vale True si la automatización llegó aquí por la salida «Sin respuesta».'}
            {currentVar.startsWith('flow_') && `Corresponde al campo "${currentVar.replace('flow_', '')}" de la respuesta del WhatsApp Flow.`}
            {!currentVar && 'Selecciona qué dato quieres evaluar para decidir el siguiente paso.'}
          </p>
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4, fontWeight: 600 }}>Comparar con</label>
          <select value={(config.operator as string) || 'equals'} onChange={(e) => set('operator', e.target.value)} style={{ width: '100%', padding: 8, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }}>
            <option value="equals">es igual a</option>
            <option value="contains">contiene el texto</option>
            <option value="not_empty">tiene algún valor (no vacío)</option>
          </select>
        </div>
        {(config.operator as string) !== 'not_empty' && (
          <div>
            <label style={{ fontSize: 13, display: 'block', marginBottom: 4, fontWeight: 600 }}>Valor esperado</label>
            <input value={(config.value as string) || ''} onChange={(e) => set('value', e.target.value)} placeholder="Ej: compra" style={{ width: '100%', padding: 8, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }} />
          </div>
        )}
        <div style={{ padding: 8, background: 'var(--bg2)', borderRadius: 8, fontSize: 12, color: 'var(--fg2)' }}>
          <strong>Resultado:</strong> Si se cumple → sale por <span style={{ color: '#22c55e', fontWeight: 600 }}>●  Sí (verde, derecha)</span>. Si no → sale por <span style={{ color: '#ef4444', fontWeight: 600 }}>● No (rojo, izquierda)</span>.
        </div>
      </div>
    );
  }

  if (nodeType === 'delay') {
    return (
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Minutos de espera</label>
        <input type="number" min={1} value={(config.delay_minutes as number) || 1} onChange={(e) => set('delay_minutes', parseInt(e.target.value) || 1)} style={{ width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }} />
        <p style={{ fontSize: 11, color: 'var(--fg2)', marginTop: 4 }}>
          La automatización se pausa y sigue sola cuando pasa el tiempo (el reloj se revisa cada 30 segundos). Los mensajes del cliente no la adelantan.
        </p>
      </div>
    );
  }

  if (nodeType === 'handoff') {
    return (
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>ID de usuario asignado (opcional)</label>
        <input value={(config.assign_user_id as string) || ''} onChange={(e) => set('assign_user_id', e.target.value)} placeholder="Dejar vacío para no asignar" style={{ width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }} />
      </div>
    );
  }

  if (nodeType === 'send_flow') {
    const selectedFlow = waFlows.find((f) => f.id === config.wa_flow_id);
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>WhatsApp Flow</label>
          <select value={(config.wa_flow_id as string) || ''} onChange={(e) => set('wa_flow_id', e.target.value)} style={{ width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }}>
            <option value="">— Seleccionar flow —</option>
            {waFlows.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name} ({f.status}{f.meta_flow_id ? ` · ${f.meta_flow_id}` : ''})
              </option>
            ))}
          </select>
          {selectedFlow && !selectedFlow.meta_flow_id && (
            <p style={{ fontSize: 11, color: 'var(--bad)', marginTop: 4 }}>⚠ Este flow no está publicado en Meta. Publícalo primero o se enviará en modo borrador.</p>
          )}
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Texto del mensaje</label>
          <textarea value={(config.body_text as string) || ''} onChange={(e) => set('body_text', e.target.value)} rows={2} placeholder="Completa el formulario" style={{ width: '100%', padding: 8, borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }} />
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Texto del botón (CTA)</label>
          <input value={(config.flow_cta as string) || 'Abrir'} onChange={(e) => set('flow_cta', e.target.value)} placeholder="Abrir" style={{ width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }} />
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Pantalla inicial (opcional)</label>
          <input value={(config.screen as string) || ''} onChange={(e) => set('screen', e.target.value)} placeholder="Ej: WELCOME (vacío = la primera)" style={{ width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }} />
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Timeout (minutos)</label>
          <input type="number" min={1} value={(config.timeout_minutes as number) || 120} onChange={(e) => set('timeout_minutes', parseInt(e.target.value) || 120)} style={{ width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }} />
        </div>
        <div style={{ padding: 8, background: 'var(--bg2)', borderRadius: 8, fontSize: 12, color: 'var(--fg2)' }}>
          ⏰ Si no lo completa a tiempo, sigue por la salida naranja «Sin respuesta».<br />
          💡 Al enviar el flow, la automatización <strong>espera</strong> la respuesta del usuario. Cuando responde, los datos quedan en variables como <code>{'{{flow_tipo}}'}</code>, <code>{'{{flow_nombre}}'}</code>, etc. Usa un nodo <strong>Condición</strong> después para ramificar.
        </div>
      </div>
    );
  }

  if (nodeType === 'schedule_appointment') {
    const inputStyle = { width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 };
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Tipo de cita</label>
          <select value={(config.appointment_type as string) || 'call'} onChange={(e) => set('appointment_type', e.target.value)} style={inputStyle}>
            <option value="call">Llamada</option>
            <option value="visit">Visita</option>
            <option value="meeting">Reunión</option>
          </select>
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Duración (minutos)</label>
          <input type="number" min={10} max={480} value={(config.duration_minutes as number) || 30} onChange={(e) => set('duration_minutes', parseInt(e.target.value) || 30)} style={inputStyle} />
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Días a mostrar</label>
          <input type="number" min={1} max={14} value={(config.days_ahead as number) || 7} onChange={(e) => set('days_ahead', parseInt(e.target.value) || 7)} style={inputStyle} />
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Mensaje al cliente</label>
          <textarea rows={2} value={(config.body_text as string) || ''} onChange={(e) => set('body_text', e.target.value)} placeholder="Elige un horario para tu cita" style={{ ...inputStyle, resize: 'vertical' }} />
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Texto del botón</label>
          <input value={(config.button_text as string) || ''} onChange={(e) => set('button_text', e.target.value)} placeholder="Ver horarios" style={inputStyle} />
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Mensaje de confirmación</label>
          <textarea rows={2} value={(config.confirmation_text as string) || ''} onChange={(e) => set('confirmation_text', e.target.value)} placeholder="Tu cita fue agendada para {{appointment_date}} a las {{appointment_time}}" style={{ ...inputStyle, resize: 'vertical' }} />
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Sin disponibilidad</label>
          <textarea rows={2} value={(config.no_slots_text as string) || ''} onChange={(e) => set('no_slots_text', e.target.value)} placeholder="No hay horarios disponibles, te contactaremos pronto" style={{ ...inputStyle, resize: 'vertical' }} />
        </div>
        <div style={{ padding: 8, background: 'var(--bg2)', borderRadius: 8, fontSize: 12, color: 'var(--fg2)' }}>
          📅 Muestra slots disponibles del agente asignado como lista interactiva de WhatsApp. El cliente elige y la cita se crea automáticamente. Conecta la salida <b>derecha</b> para cuando no hay slots.
          <br />Variables: <code>{'{{appointment_date}}'}</code>, <code>{'{{appointment_time}}'}</code>
        </div>
      </div>
    );
  }

  if (nodeType === 'wait_flow_response') {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div>
          <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Timeout (minutos)</label>
          <input type="number" min={1} value={(config.timeout_minutes as number) || 120} onChange={(e) => set('timeout_minutes', parseInt(e.target.value) || 120)} style={{ width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 }} />
        </div>
        <div>
          <label style={{ fontSize: 13, display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
            <input type="checkbox" checked={config.ignore_non_flow !== false} onChange={(e) => set('ignore_non_flow', e.target.checked)} />
            Ignorar mensajes que no sean respuestas de flow
          </label>
          <p style={{ fontSize: 11, color: 'var(--fg2)', marginTop: 4 }}>Si está activo, solo avanza cuando el usuario responda un WhatsApp Flow. Mensajes de texto se ignoran.</p>
        </div>
        <div style={{ padding: 8, background: 'var(--bg2)', borderRadius: 8, fontSize: 12, color: 'var(--fg2)' }}>
          💡 Usa este nodo si el flow se envió por otro medio (template, manual). Los datos de la respuesta quedan en <code>{'{{flow_campo}}'}</code>.
        </div>
        {TIMEOUT_HINT}
      </div>
    );
  }

  if (nodeType === 'wait') {
    return (
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Timeout (minutos)</label>
        <input type="number" min={1} value={(config.timeout_minutes as number) || 60} onChange={(e) => set('timeout_minutes', parseInt(e.target.value) || 60)} style={{ width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13, marginBottom: 8 }} />
        {TIMEOUT_HINT}
      </div>
    );
  }

  return <p style={{ fontSize: 13, color: 'var(--fg2)' }}>Sin configuración adicional.</p>;
}


// ── Enviar lista ─────────────────────────────────────────────────────────────
// Límites de WhatsApp Cloud API (Interactive list messages): cuerpo 4096,
// encabezado y pie 60, botón 20, hasta 10 secciones (título 24, obligatorio) y
// hasta 10 filas EN TOTAL (id 200, título 24, descripción 72).
const LIST = { body: 4096, header: 60, footer: 60, button: 20, sections: 10, sectionTitle: 24, rows: 10, rowTitle: 24, rowDesc: 72 };

type ListRow = { id: string; title: string; description?: string };
type ListSection = { title: string; rows: ListRow[] };

const fieldStyle = { width: '100%', padding: 6, borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--fg)', fontSize: 13 } as const;

function Counter({ value, max }: { value: string; max: number }) {
  return <span style={{ fontSize: 10, color: value.length > max ? 'var(--bad)' : 'var(--fg2)', float: 'right' }}>{value.length}/{max}</span>;
}

function SendListEditor({ config, onChange }: { config: Record<string, unknown>; onChange: (c: Record<string, unknown>) => void }) {
  const set = (key: string, val: unknown) => onChange({ ...config, [key]: val });
  const sections: ListSection[] = Array.isArray(config.sections) ? (config.sections as ListSection[]) : [];
  const totalRows = sections.reduce((n, s) => n + (s.rows?.length || 0), 0);
  const text = (config.text as string) || '';
  const buttonText = (config.button_text as string) || '';
  const header = (config.header as string) || '';
  const footer = (config.footer as string) || '';

  const setSections = (next: ListSection[]) => set('sections', next);
  const updateSection = (i: number, patch: Partial<ListSection>) => setSections(sections.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const updateRow = (i: number, r: number, patch: Partial<ListRow>) =>
    updateSection(i, { rows: sections[i].rows.map((row, k) => (k === r ? { ...row, ...patch } : row)) });
  const nextRowId = () => {
    const ids = new Set(sections.flatMap((s) => s.rows.map((r) => r.id)));
    let n = totalRows + 1;
    while (ids.has(`opcion_${n}`)) n += 1;
    return `opcion_${n}`;
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Encabezado (opcional) <Counter value={header} max={LIST.header} /></label>
        <input value={header} maxLength={LIST.header} onChange={(e) => set('header', e.target.value)} style={fieldStyle} />
      </div>
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Texto del mensaje <Counter value={text} max={LIST.body} /></label>
        <textarea value={text} maxLength={LIST.body} rows={3} onChange={(e) => set('text', e.target.value)} placeholder="Elige una opción" style={{ ...fieldStyle, resize: 'vertical' }} />
      </div>
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Texto del botón <Counter value={buttonText} max={LIST.button} /></label>
        <input value={buttonText} maxLength={LIST.button} onChange={(e) => set('button_text', e.target.value)} placeholder="Ver opciones" style={fieldStyle} />
      </div>
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Pie (opcional) <Counter value={footer} max={LIST.footer} /></label>
        <input value={footer} maxLength={LIST.footer} onChange={(e) => set('footer', e.target.value)} style={fieldStyle} />
      </div>

      <div style={{ fontSize: 13, fontWeight: 600 }}>Secciones y opciones <span style={{ fontWeight: 400, color: totalRows > LIST.rows ? 'var(--bad)' : 'var(--fg2)', fontSize: 11 }}>({totalRows}/{LIST.rows} opciones)</span></div>
      {sections.map((sec, i) => (
        <div key={i} style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', gap: 4 }}>
            <input value={sec.title} maxLength={LIST.sectionTitle} onChange={(e) => updateSection(i, { title: e.target.value })} placeholder={`Título de la sección (máx. ${LIST.sectionTitle})`} style={{ ...fieldStyle, fontWeight: 600 }} />
            <button onClick={() => setSections(sections.filter((_, j) => j !== i))} aria-label="Quitar sección" style={{ background: 'none', border: 'none', color: 'var(--bad)', cursor: 'pointer' }}>×</button>
          </div>
          {sec.rows.map((row, r) => (
            <div key={r} style={{ display: 'flex', flexDirection: 'column', gap: 3, paddingLeft: 8, borderLeft: '2px solid var(--border)' }}>
              <div style={{ display: 'flex', gap: 4 }}>
                <input value={row.title} maxLength={LIST.rowTitle} onChange={(e) => updateRow(i, r, { title: e.target.value })} placeholder={`Opción (máx. ${LIST.rowTitle})`} style={fieldStyle} />
                <button onClick={() => updateSection(i, { rows: sec.rows.filter((_, k) => k !== r) })} aria-label="Quitar opción" style={{ background: 'none', border: 'none', color: 'var(--bad)', cursor: 'pointer' }}>×</button>
              </div>
              <input value={row.description || ''} maxLength={LIST.rowDesc} onChange={(e) => updateRow(i, r, { description: e.target.value })} placeholder={`Descripción opcional (máx. ${LIST.rowDesc})`} style={{ ...fieldStyle, fontSize: 12 }} />
              <span style={{ fontSize: 10, color: 'var(--fg2)' }}>ID: <code>{row.id}</code></span>
            </div>
          ))}
          {totalRows < LIST.rows && (
            <button onClick={() => updateSection(i, { rows: [...sec.rows, { id: nextRowId(), title: '' }] })} style={{ fontSize: 12, color: 'var(--accent)', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left' }}>+ Agregar opción</button>
          )}
        </div>
      ))}
      {sections.length < LIST.sections && totalRows < LIST.rows && (
        <button onClick={() => setSections([...sections, { title: '', rows: [{ id: nextRowId(), title: '' }] }])} style={{ fontSize: 12, color: 'var(--accent)', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left' }}>+ Agregar sección</button>
      )}
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Tiempo límite para responder (minutos)</label>
        <input type="number" min={1} value={(config.timeout_minutes as number) || 60} onChange={(e) => set('timeout_minutes', parseInt(e.target.value) || 60)} style={fieldStyle} />
      </div>
      <div style={{ padding: 8, background: 'var(--bg2)', borderRadius: 8, fontSize: 12, color: 'var(--fg2)' }}>
        💡 WhatsApp permite hasta {LIST.rows} opciones en total. La opción elegida queda en <code>{'{{last_list_id}}'}</code> (su ID) y <code>{'{{last_input}}'}</code> (su título): usa un nodo <b>Condición</b> para ramificar.
      </div>
      {TIMEOUT_HINT}
    </div>
  );
}

// ── Enviar plantilla ─────────────────────────────────────────────────────────
function SendTemplateEditor({ config, onChange, templates }: { config: Record<string, unknown>; onChange: (c: Record<string, unknown>) => void; templates: MessageTemplate[] }) {
  const selected = templates.find((t) => t.id === config.template_id);
  const values = (config.values as Record<string, string>) || {};
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div>
        <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>Plantilla aprobada</label>
        <select value={(config.template_id as string) || ''} onChange={(e) => onChange({ ...config, template_id: e.target.value, values: {} })} style={fieldStyle}>
          <option value="">— Elegir —</option>
          {templates.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.language})</option>)}
        </select>
        {templates.length === 0 && (
          <p style={{ fontSize: 11, color: 'var(--bad)', marginTop: 4 }}>No hay plantillas aprobadas. Sincronízalas en la sección Plantillas.</p>
        )}
      </div>
      {selected && (
        <>
          <div style={{ whiteSpace: 'pre-wrap', fontSize: 12, background: 'var(--bg2)', borderRadius: 8, padding: 8 }}>{selected.body_text || '(sin texto)'}</div>
          {selected.fields.map((f) => (
            <div key={f.key}>
              <label style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>{f.label}</label>
              <input value={values[f.key] ?? ''} placeholder={f.example || 'Texto o {{variable}}'} onChange={(e) => onChange({ ...config, values: { ...values, [f.key]: e.target.value } })} style={fieldStyle} />
            </div>
          ))}
        </>
      )}
      <div style={{ padding: 8, background: 'var(--bg2)', borderRadius: 8, fontSize: 12, color: 'var(--fg2)' }}>
        📨 Las plantillas se pueden enviar aunque hayan pasado más de 24 h desde el último mensaje del cliente. Puedes usar variables de la automatización, como <code>{'{{flow_nombre}}'}</code>. Solo WhatsApp.
      </div>
    </div>
  );
}

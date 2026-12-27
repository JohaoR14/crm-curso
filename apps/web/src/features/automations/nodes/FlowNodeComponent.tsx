import { Handle, Position, type NodeProps } from '@xyflow/react';

const TYPE_LABELS: Record<string, string> = {
  start: '▶ Inicio',
  send_text: '💬 Enviar texto',
  send_buttons: '🔘 Botones',
  send_list: '📋 Lista',
  send_flow: '📱 Enviar Flow',
  send_template: '📨 Plantilla',
  schedule_appointment: '📅 Agendar cita',
  wait: '⏳ Esperar',
  wait_flow_response: '📲 Esperar Flow',
  condition: '❓ Condición',
  delay: '⏱ Delay',
  handoff: '🤝 Transferir',
  end: '⏹ Fin',
};

const TYPE_COLORS: Record<string, string> = {
  start: '#25D366',
  send_text: '#0088cc',
  send_buttons: '#7c3aed',
  send_list: '#db2777',
  send_flow: '#075E54',
  send_template: '#128C7E',
  schedule_appointment: '#0d9488',
  wait: '#f59e0b',
  wait_flow_response: '#075E54',
  condition: '#ef4444',
  delay: '#6b7280',
  handoff: '#10b981',
  end: '#374151',
};

/** Nodos que esperan respuesta: tienen salida "Sin respuesta" (timeout). */
const TIMEOUT_NODES = new Set(['wait', 'send_buttons', 'send_list', 'send_flow', 'wait_flow_response']);

const handleStyle = (color: string) => ({
  background: color,
  width: 8,
  height: 8,
  border: '1.5px solid #fff',
  boxShadow: '0 0 2px rgba(0,0,0,0.2)',
});

export function FlowNodeComponent({ data, selected }: NodeProps) {
  const nodeType = (data as { nodeType: string }).nodeType;
  const config = (data as { config: Record<string, unknown> }).config || {};
  const label = TYPE_LABELS[nodeType] || nodeType;
  const color = TYPE_COLORS[nodeType] || '#6b7280';

  let preview = '';
  if (nodeType === 'send_text' && config.text) {
    const t = config.text as string;
    preview = t.length > 40 ? t.slice(0, 40) + '…' : t;
  } else if (nodeType === 'send_buttons' && config.buttons) {
    const btns = config.buttons as Array<{ title: string }>;
    preview = btns.map((b) => b.title).join(' | ');
  } else if (nodeType === 'condition' && config.variable) {
    preview = `${config.variable} ${config.operator || '='} ${config.value || ''}`;
  } else if (nodeType === 'send_flow' && config.body_text) {
    const t = config.body_text as string;
    preview = t.length > 35 ? t.slice(0, 35) + '…' : t;
  } else if (nodeType === 'schedule_appointment') {
    const types: Record<string, string> = { call: 'Llamada', visit: 'Visita', meeting: 'Reunión' };
    preview = `${types[(config.appointment_type as string) || 'call'] || 'Llamada'} · ${config.duration_minutes || 30}min · sin slots → derecha`;
  } else if (nodeType === 'send_list' && Array.isArray(config.sections)) {
    const rows = (config.sections as Array<{ rows?: Array<{ title: string }> }>).flatMap((sec) => sec.rows || []);
    preview = rows.length ? `${rows.length} opciones: ${rows.map((r) => r.title).join(' | ')}` : '';
  } else if (nodeType === 'send_template' && config.template_id) {
    preview = 'Plantilla configurada';
  } else if (nodeType === 'delay') {
    preview = `${config.delay_minutes || 1} min`;
  } else if (nodeType === 'wait_flow_response') {
    preview = `timeout: ${config.timeout_minutes || 120}min`;
  }

  return (
    <div style={{
      background: 'var(--bg, #fff)',
      border: `2px solid ${selected ? 'var(--accent, #0066cc)' : color}`,
      borderRadius: 10,
      padding: 0,
      minWidth: 180,
      position: 'relative',
      boxShadow: selected ? `0 0 0 2px ${color}40` : '0 1px 4px rgba(0,0,0,0.1)',
    }}>
      {nodeType !== 'start' && (
        <Handle type="target" position={Position.Top} style={handleStyle(color)} />
      )}
      <div style={{
        background: color,
        color: '#fff',
        padding: '8px 14px',
        borderRadius: nodeType === 'start' ? '8px 8px 0 0' : '0',
        marginTop: nodeType !== 'start' ? 0 : 0,
        fontSize: 13,
        fontWeight: 600,
      }}>
        {label}
      </div>
      {preview && (
        <div style={{ padding: '6px 14px', fontSize: 12, color: 'var(--fg2, #666)', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {preview}
        </div>
      )}
      {nodeType !== 'end' && (
        <Handle type="source" position={Position.Bottom} id="default" style={handleStyle(color)} />
      )}
      {nodeType === 'condition' && (
        <>
          <Handle type="source" position={Position.Right} id="true" style={{ ...handleStyle('#22c55e'), top: '50%' }} />
          <Handle type="source" position={Position.Left} id="false" style={{ ...handleStyle('#ef4444'), top: '50%' }} />
        </>
      )}
      {TIMEOUT_NODES.has(nodeType) && (
        <Handle type="source" position={Position.Right} id="timeout" title="Sin respuesta (tiempo límite)" style={{ ...handleStyle('#f59e0b'), top: '50%' }} />
      )}
      {nodeType === 'schedule_appointment' && (
        <Handle type="source" position={Position.Right} id="no_slots" style={{ ...handleStyle('#ef4444'), top: '50%' }} />
      )}
      {nodeType === 'end' && (
        <div style={{ height: 4 }} />
      )}
    </div>
  );
}

/** Chip color per stage — values/order/labels come from GET /api/crm/pipeline-stages
 * everywhere that lets the user pick one; this only maps each value to a CSS class,
 * mirroring services/crm.py's PIPELINE_STAGES. */
export const STAGE_CLS: Record<string, string> = {
  nuevo: 'chip',
  contactado: 'chip pr',
  cotizando: 'chip warn',
  negociando: 'chip warn',
  ganado: 'chip ok',
  perdido: 'chip bad',
  en_evaluacion: 'chip pr',
  evaluacion_incompleta: 'chip warn',
  sin_coincidencias: 'chip bad',
  catalogo_enviado: 'chip pr',
  interesado: 'chip ok',
  agenda_incompleta: 'chip warn',
  cita_agendada: 'chip ok',
  propietario_lima: 'chip pr',
  propietario_fuera_lima: 'chip pr',
  sin_respuesta: 'chip bad',
};

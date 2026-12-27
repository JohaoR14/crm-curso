import { api, ApiError } from '../../lib/api';
import { navigate } from '../../lib/route';

/** "Abrir chat" desde el CRM: busca la conversación del contacto y la abre. */
export async function openContactChat(contactId: string): Promise<void> {
  try {
    const res = await api.get<{ conversation_id: string; status: string }>(`/api/crm/contacts/${contactId}/conversation`);
    navigate(['conversations', res.conversation_id]);
  } catch (err) {
    window.alert(err instanceof ApiError ? err.message : 'No se pudo abrir el chat de este contacto');
  }
}

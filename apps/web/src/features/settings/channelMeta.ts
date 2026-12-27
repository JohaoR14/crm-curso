import type { ChannelType } from '../../lib/types';

export const CHANNEL_META: Record<
  ChannelType,
  { accountLabel: string; accountPlaceholder: string; tokenLabel: string; tokenHint: string; docsUrl: string; docsLabel: string; wabaLabel?: string; wabaPlaceholder?: string; wabaHint?: string }
> = {
  whatsapp: {
    accountLabel: 'ID de número de teléfono (Phone Number ID)',
    accountPlaceholder: 'p. ej. 109876543210987',
    tokenLabel: 'Token de acceso',
    tokenHint:
      'El token temporal del panel de pruebas expira en 24 horas. Para producción, crea un usuario del sistema en Configuración del negocio (Business Settings), asígnale tu app y tu cuenta de WhatsApp Business con control total, y genera ahí un token permanente.',
    docsUrl: 'https://developers.facebook.com/docs/whatsapp/cloud-api/get-started',
    docsLabel: 'Guía oficial: WhatsApp Cloud API · Get Started',
    wabaLabel: 'ID de cuenta de WhatsApp Business (WABA ID)',
    wabaPlaceholder: 'p. ej. 187041759078926',
    wabaHint: 'Se encuentra en Meta Business Suite → Configuración del negocio → Cuentas → Cuentas de WhatsApp. Es distinto al Phone Number ID.',
  },
  instagram: {
    accountLabel: 'ID de la cuenta profesional de Instagram',
    accountPlaceholder: 'p. ej. 17841400000000000',
    tokenLabel: 'Token de acceso',
    tokenHint:
      'Requiere una cuenta de Instagram profesional (empresa o creador) conectada a una página de Facebook, con el permiso de mensajería de tu app habilitado. El tipo exacto de token (de Instagram o de la página) depende de si usas Business Login for Instagram o Facebook Login.',
    docsUrl: 'https://developers.facebook.com/docs/instagram-platform/webhooks',
    docsLabel: 'Guía oficial: Instagram Platform · Webhooks',
  },
  messenger: {
    accountLabel: 'ID de la página de Facebook (Page ID)',
    accountPlaceholder: 'p. ej. 123456789012345',
    tokenLabel: 'Token de acceso de la página (Page Access Token)',
    tokenHint: 'Se genera en el panel de tu app, en Messenger · Configuración · Generación de tokens, eligiendo tu página.',
    docsUrl: 'https://developers.facebook.com/docs/messenger-platform/getting-started/quick-start',
    docsLabel: 'Guía oficial: Messenger Platform · Quick Start',
  },
};

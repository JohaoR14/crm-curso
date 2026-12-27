import { LogoInstagram, LogoMessenger, LogoWhatsapp } from './icons/brands';
import type { ChannelType } from '../lib/types';

const BRAND: Record<ChannelType, { cls: string; label: string; Logo: typeof LogoWhatsapp }> = {
  whatsapp: { cls: 'ch wa', label: 'WhatsApp', Logo: LogoWhatsapp },
  instagram: { cls: 'ch ig', label: 'Instagram', Logo: LogoInstagram },
  messenger: { cls: 'ch ms', label: 'Messenger', Logo: LogoMessenger },
};

/** Colored circular badge with the channel's official brand mark (white on brand color). */
export function ChannelBadge({ channel, size = 22 }: { channel: ChannelType; size?: number }) {
  const { cls, label, Logo } = BRAND[channel];
  return (
    <span className={cls} style={{ width: size, height: size }} title={label}>
      <Logo size={Math.round(size * 0.58)} aria-label={label} role="img" />
    </span>
  );
}

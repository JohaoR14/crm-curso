import { useEffect, useRef, useState } from 'react';
import { IconBell } from '../../components/icons';
import { api } from '../../lib/api';
import { formatClock } from '../../lib/time';
import type { Message } from '../../lib/types';

function fmt(s: number) {
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}:${sec.toString().padStart(2, '0')}`;
}

function AudioPlayer({ messageId, inbound }: { messageId: string; inbound: boolean }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const barRef = useRef<HTMLDivElement>(null);
  const [src, setSrc] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [progress, setProgress] = useState(0);
  const [duration, setDuration] = useState(0);
  const [currentTime, setCurrentTime] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api.raw(`/api/conversations/media/${messageId}`).then((blob) => {
      if (cancelled) return;
      setSrc(URL.createObjectURL(blob));
      setLoading(false);
    }).catch(() => {
      if (!cancelled) { setError(true); setLoading(false); }
    });
    return () => { cancelled = true; };
  }, [messageId]);

  useEffect(() => {
    const a = audioRef.current;
    if (!a) return;
    const onTime = () => {
      setCurrentTime(a.currentTime);
      setProgress(a.duration ? (a.currentTime / a.duration) * 100 : 0);
    };
    const onMeta = () => setDuration(a.duration);
    const onEnd = () => { setPlaying(false); setProgress(0); setCurrentTime(0); };
    a.addEventListener('timeupdate', onTime);
    a.addEventListener('loadedmetadata', onMeta);
    a.addEventListener('ended', onEnd);
    return () => { a.removeEventListener('timeupdate', onTime); a.removeEventListener('loadedmetadata', onMeta); a.removeEventListener('ended', onEnd); };
  }, [src]);

  const toggle = () => {
    const a = audioRef.current;
    if (!a) return;
    if (playing) a.pause();
    else a.play();
    setPlaying(!playing);
  };

  const seek = (e: React.MouseEvent) => {
    const a = audioRef.current;
    const bar = barRef.current;
    if (!a || !bar || !a.duration) return;
    const rect = bar.getBoundingClientRect();
    const pct = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    a.currentTime = pct * a.duration;
  };

  const accent = inbound ? 'var(--pr)' : 'rgba(255,255,255,0.85)';
  const trackBg = inbound ? 'var(--bd)' : 'rgba(255,255,255,0.25)';
  const textColor = inbound ? 'var(--tx2)' : 'rgba(255,255,255,0.7)';

  if (error) return <span style={{ fontSize: 13, color: textColor }}>No se pudo cargar el audio</span>;

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 200, padding: '2px 0' }}>
        <div style={{ width: 36, height: 36, borderRadius: '50%', background: accent, display: 'flex', alignItems: 'center', justifyContent: 'center', opacity: 0.5 }}>
          <svg width={16} height={16} viewBox="0 0 24 24" fill={inbound ? '#fff' : 'var(--pr)'}><path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3z" /><path d="M17 11c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z" /></svg>
        </div>
        <div style={{ flex: 1 }}>
          <div style={{ height: 4, borderRadius: 2, background: trackBg }} />
          <div style={{ fontSize: 11, color: textColor, marginTop: 4 }}>Cargando...</div>
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 200, padding: '2px 0' }}>
      {src && <audio ref={audioRef} src={src} preload="metadata" />}
      <button
        type="button"
        onClick={toggle}
        style={{ width: 36, height: 36, borderRadius: '50%', background: accent, border: 'none', cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}
      >
        {playing ? (
          <svg width={16} height={16} viewBox="0 0 24 24" fill={inbound ? '#fff' : 'var(--pr)'}><rect x={6} y={4} width={4} height={16} rx={1} /><rect x={14} y={4} width={4} height={16} rx={1} /></svg>
        ) : (
          <svg width={16} height={16} viewBox="0 0 24 24" fill={inbound ? '#fff' : 'var(--pr)'}><path d="M8 5v14l11-7z" /></svg>
        )}
      </button>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div ref={barRef} onClick={seek} style={{ height: 4, borderRadius: 2, background: trackBg, cursor: 'pointer', position: 'relative' }}>
          <div style={{ height: '100%', borderRadius: 2, background: accent, width: `${progress}%`, transition: 'width 0.1s linear', position: 'relative' }}>
            <div style={{ position: 'absolute', right: -5, top: -3, width: 10, height: 10, borderRadius: '50%', background: accent }} />
          </div>
        </div>
        <div style={{ fontSize: 11, color: textColor, marginTop: 4 }}>
          {playing || currentTime > 0 ? fmt(currentTime) : duration > 0 ? fmt(duration) : '0:00'}
        </div>
      </div>
      <svg width={18} height={18} viewBox="0 0 24 24" fill={accent} style={{ flexShrink: 0, opacity: 0.6 }}><path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3z" /><path d="M17 11c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z" /></svg>
    </div>
  );
}

function MediaImage({ messageId }: { messageId: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api.raw(`/api/conversations/media/${messageId}`).then((blob) => {
      if (cancelled) return;
      setSrc(URL.createObjectURL(blob));
      setLoading(false);
    }).catch(() => {
      if (!cancelled) { setError(true); setLoading(false); }
    });
    return () => { cancelled = true; };
  }, [messageId]);

  if (error) return <span style={{ fontSize: 13, color: 'var(--tx2)' }}>No se pudo cargar la imagen</span>;
  if (loading) return <div style={{ width: 200, height: 150, borderRadius: 8, background: 'rgba(0,0,0,0.06)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, color: 'var(--tx2)' }}>Cargando...</div>;

  return (
    <>
      <img
        src={src!}
        alt=""
        onClick={() => setFullscreen(true)}
        style={{ maxWidth: 260, maxHeight: 300, borderRadius: 8, cursor: 'pointer', display: 'block' }}
      />
      {fullscreen && (
        <>
          <div className="scrim" style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.8)', zIndex: 1000 }} onClick={() => setFullscreen(false)} />
          <img src={src!} alt="" onClick={() => setFullscreen(false)} style={{ position: 'fixed', top: '50%', left: '50%', transform: 'translate(-50%,-50%)', maxWidth: '90vw', maxHeight: '90vh', borderRadius: 8, zIndex: 1001, cursor: 'zoom-out' }} />
        </>
      )}
    </>
  );
}

function MediaVideo({ messageId }: { messageId: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api.raw(`/api/conversations/media/${messageId}`).then((blob) => {
      if (cancelled) return;
      setSrc(URL.createObjectURL(blob));
      setLoading(false);
    }).catch(() => {
      if (!cancelled) { setError(true); setLoading(false); }
    });
    return () => { cancelled = true; };
  }, [messageId]);

  if (error) return <span style={{ fontSize: 13, color: 'var(--tx2)' }}>No se pudo cargar el video</span>;
  if (loading) return <div style={{ width: 260, height: 180, borderRadius: 8, background: 'rgba(0,0,0,0.06)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, color: 'var(--tx2)' }}>Cargando video...</div>;

  return <video src={src!} controls style={{ maxWidth: 260, maxHeight: 300, borderRadius: 8, display: 'block' }} />;
}

function MediaSticker({ messageId }: { messageId: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api.raw(`/api/conversations/media/${messageId}`).then((blob) => {
      if (cancelled) return;
      setSrc(URL.createObjectURL(blob));
    }).catch(() => {
      if (!cancelled) setError(true);
    });
    return () => { cancelled = true; };
  }, [messageId]);

  if (error) return <span style={{ fontSize: 13, color: 'var(--tx2)' }}>Sticker</span>;
  if (!src) return <div style={{ width: 120, height: 120 }} />;

  return <img src={src} alt="Sticker" style={{ width: 120, height: 120, objectFit: 'contain' }} />;
}

function MediaDocument({ messageId, content }: { messageId: string; content: string }) {
  const [downloading, setDownloading] = useState(false);

  const download = async () => {
    setDownloading(true);
    try {
      const blob = await api.raw(`/api/conversations/media/${messageId}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = content || 'documento';
      a.click();
      URL.revokeObjectURL(url);
    } catch { /* ignore */ }
    setDownloading(false);
  };

  return (
    <button type="button" onClick={download} disabled={downloading} style={{ display: 'flex', alignItems: 'center', gap: 8, background: 'rgba(0,0,0,0.06)', border: 'none', borderRadius: 8, padding: '8px 12px', cursor: 'pointer', fontSize: 13, color: 'var(--tx)' }}>
      <svg width={20} height={20} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
        <polyline points="14 2 14 8 20 8" />
        <line x1="16" y1="13" x2="8" y2="13" />
        <line x1="16" y1="17" x2="8" y2="17" />
      </svg>
      <span style={{ maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
        {downloading ? 'Descargando...' : content || 'Documento'}
      </span>
    </button>
  );
}

function parseMeta(message: Message): Record<string, unknown> {
  try {
    const m = JSON.parse(message.metadata_json || '{}');
    return m && typeof m === 'object' ? m : {};
  } catch {
    return {};
  }
}

function humanizeKey(key: string): string {
  const t = key.replace(/[_-]+/g, ' ').trim();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : key;
}

function formatFlowValue(value: unknown): string {
  if (typeof value === 'boolean') return value ? 'Sí' : 'No';
  if (Array.isArray(value)) return value.map(formatFlowValue).join(', ');
  if (value && typeof value === 'object') return JSON.stringify(value);
  const text = value == null ? '' : String(value);
  // Horario del flow de citas: slot_<usuario>_<inicio ISO>_<fin ISO>
  if (text.startsWith('slot_')) {
    const parts = text.split('_');
    if (parts.length >= 4) {
      const d = new Date(parts[2]);
      if (!Number.isNaN(d.getTime())) {
        const [date, time] = parts[2].split('T');
        const [y, mo, da] = date.split('-');
        return `${da}/${mo}/${y} ${(time || '').slice(0, 5)}`;
      }
    }
  }
  return text;
}

/** Respuesta de un WhatsApp Flow, legible: "Campo: valor". */
function FlowResponse({ response }: { response: Record<string, unknown> }) {
  const rows = Object.entries(response)
    .filter(([k]) => k !== 'flow_token' && !k.startsWith('_'))
    .map(([k, v]) => [humanizeKey(k), formatFlowValue(v)] as const)
    .filter(([, v]) => v.trim() !== '');
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
      <div style={{ fontSize: 11, fontWeight: 600, opacity: 0.75, marginBottom: 2 }}>📋 Formulario respondido</div>
      {rows.length === 0 ? <span>(sin datos)</span> : rows.map(([k, v]) => (
        <div key={k} style={{ fontSize: 13, lineHeight: 1.4 }}>
          <b>{k}:</b> {v}
        </div>
      ))}
    </div>
  );
}

function IconReply({ size = 14 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
      <polyline points="9 17 4 12 9 7" />
      <path d="M20 18v-2a4 4 0 0 0-4-4H4" />
    </svg>
  );
}

export function MessageBubble({ message, onReply }: { message: Message; onReply?: (message: Message) => void }) {
  const side = message.direction === 'inbound' ? 'l' : 'r';
  const pending = message.status === 'queued';
  const bubbleCls = message.direction === 'inbound' ? 'in' : pending ? 'pl' : message.is_ai ? 'ai' : 'as';

  const [menuPos, setMenuPos] = useState<{ x: number; y: number } | null>(null);
  const longPressTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const openMenu = (x: number, y: number) => {
    if (!onReply || pending) return;
    setMenuPos({ x, y });
  };

  const handleContextMenu = (e: React.MouseEvent) => {
    e.preventDefault();
    openMenu(e.clientX, e.clientY);
  };

  const handleTouchStart = (e: React.TouchEvent) => {
    const touch = e.touches[0];
    const x = touch.clientX;
    const y = touch.clientY;
    longPressTimer.current = setTimeout(() => {
      openMenu(x, y);
    }, 500);
  };

  const handleTouchEnd = () => {
    if (longPressTimer.current) {
      clearTimeout(longPressTimer.current);
      longPressTimer.current = null;
    }
  };

  const handleReply = () => {
    setMenuPos(null);
    onReply?.(message);
  };

  return (
    <div className={`msg ${side}`}>
      {message.sender_label && <span className="org">{message.sender_label}</span>}
      <div
        className={`bub ${bubbleCls}`}
        onContextMenu={handleContextMenu}
        onTouchStart={handleTouchStart}
        onTouchEnd={handleTouchEnd}
        onTouchMove={handleTouchEnd}
      >
        {message.reply_to_preview && (
          <div
            style={{
              background: 'rgba(0,0,0,0.06)',
              borderLeft: '3px solid var(--pr)',
              borderRadius: 4,
              padding: '4px 8px',
              marginBottom: 6,
              fontSize: 12,
              color: 'var(--tx2)',
              maxHeight: 48,
              overflow: 'hidden',
              lineHeight: 1.3,
            }}
          >
            {message.reply_to_preview}
          </div>
        )}
        {message.message_subtype === 'audio' ? (
          <>
            <AudioPlayer messageId={message.id} inbound={message.direction === 'inbound'} />
            {message.content && message.content !== '[Audio]' && (
              <div style={{ marginTop: 4, fontSize: 13, lineHeight: 1.4, borderTop: '1px solid ' + (message.direction === 'inbound' ? 'var(--bd)' : 'rgba(255,255,255,0.15)'), paddingTop: 4 }}>{message.content}</div>
            )}
          </>
        ) : message.message_subtype === 'image' ? (
          <>
            <MediaImage messageId={message.id} />
            {message.content && message.content !== '[Imagen]' && (
              <div style={{ marginTop: 4, fontSize: 13, lineHeight: 1.4 }}>{message.content}</div>
            )}
          </>
        ) : message.message_subtype === 'video' ? (
          <>
            <MediaVideo messageId={message.id} />
            {message.content && message.content !== '[Video]' && (
              <div style={{ marginTop: 4, fontSize: 13, lineHeight: 1.4 }}>{message.content}</div>
            )}
          </>
        ) : message.message_subtype === 'sticker' ? (
          <MediaSticker messageId={message.id} />
        ) : message.message_subtype === 'document' ? (
          (() => {
            const meta = parseMeta(message);
            const filename = typeof meta.filename === 'string' && meta.filename ? meta.filename : message.content === '[Documento]' ? 'Documento' : message.content;
            const caption = message.content && message.content !== '[Documento]' && message.content !== filename ? message.content : '';
            return (
              <>
                <MediaDocument messageId={message.id} content={filename} />
                {caption && <div style={{ marginTop: 4, fontSize: 13, lineHeight: 1.4 }}>{caption}</div>}
              </>
            );
          })()
        ) : message.message_subtype === 'nfm_reply' && parseMeta(message).flow_response && typeof parseMeta(message).flow_response === 'object' ? (
          <FlowResponse response={parseMeta(message).flow_response as Record<string, unknown>} />
        ) : message.message_type === 'template' ? (
          <>
            <div style={{ fontSize: 11, fontWeight: 600, opacity: 0.75, marginBottom: 2 }}>
              📋 Plantilla{typeof parseMeta(message).template_name === 'string' ? `: ${parseMeta(message).template_name as string}` : ''}
            </div>
            <span style={{ whiteSpace: 'pre-wrap' }}>{message.content}</span>
          </>
        ) : (
          <span style={{ whiteSpace: 'pre-wrap' }}>{message.content}</span>
        )}
      </div>
      <span className="mt">
        {message.direction === 'outbound' && message.status === 'failed' && (
          <span className="rl">
            <IconBell size={12} strokeWidth={1.8} />
            No enviado
          </span>
        )}
        {pending ? 'Enviando…' : formatClock(message.created_at)}
      </span>

      {menuPos && (
        <>
          <div className="scrim" style={{ background: 'transparent', zIndex: 90 }} onClick={() => setMenuPos(null)} />
          <div
            className="msg-ctx-menu"
            style={{ position: 'fixed', top: menuPos.y, left: menuPos.x, zIndex: 91 }}
          >
            <button type="button" onClick={handleReply}>
              <IconReply size={14} />
              Responder
            </button>
          </div>
        </>
      )}
    </div>
  );
}

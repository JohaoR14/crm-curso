import { useEffect, useState } from 'react';
import { assetUrl } from '../lib/api';

type Props = Omit<React.ImgHTMLAttributes<HTMLImageElement>, 'src'> & { src: string | null | undefined };

export function Img({ src, alt, ...rest }: Props) {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    if (!src) { setBlobUrl(null); return; }
    if (src.startsWith('blob:') || src.startsWith('data:')) { setBlobUrl(src); return; }

    let cancelled = false;
    const fullUrl = assetUrl(src);

    fetch(fullUrl, {
      headers: { 'ngrok-skip-browser-warning': 'true' },
      credentials: 'omit',
    })
      .then((res) => {
        if (!res.ok) throw new Error(`${res.status}`);
        return res.blob();
      })
      .then((blob) => {
        if (!cancelled) {
          setBlobUrl(URL.createObjectURL(blob));
          setError(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setBlobUrl(fullUrl);
          setError(true);
        }
      });

    return () => { cancelled = true; };
  }, [src]);

  if (!src) return null;
  if (!blobUrl) return <div style={{ ...((rest.style as React.CSSProperties) || {}), background: 'var(--sf2)', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--mu)', fontSize: 10 }}>...</div>;
  return <img src={blobUrl} alt={alt ?? ''} {...rest} />;
}

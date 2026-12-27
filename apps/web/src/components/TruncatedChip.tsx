/** A `.chip`/`.tag` pill that ellipsizes long text and shows the full value in
 * a native tooltip on hover — used anywhere a manually-added tag name (which
 * can be arbitrarily long) has to fit a fixed-width row. */
export function TruncatedChip({ label, className, maxWidth = 110 }: { label: string; className: string; maxWidth?: number }) {
  return (
    <span className={className} style={{ maxWidth, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', display: 'inline-block' }} title={label}>
      {label}
    </span>
  );
}

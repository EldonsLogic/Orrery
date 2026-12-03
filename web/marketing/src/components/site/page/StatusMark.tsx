// Status marks (brand 07): the Nuqta S mark split into its two halves. Outline = open, half = one solid and one
// outline half (drafted by the AI), solid = approved by a person. Geometry from docs/brand/logo/mark-primary.svg;
// never rotated or mirrored, in either text direction. Always sits next to a text label, so it is decorative.
const UPPER = 'M40.82 103.18 L128 16 L177.64 65.64 L90.45 152.82 A35.1 35.1 0 0 1 40.82 103.18 Z';
const LOWER = 'M215.18 152.82 L128 240 L78.36 190.36 L165.55 103.18 A35.1 35.1 0 0 1 215.18 152.82 Z';
export type MarkState = 'outline' | 'half' | 'solid';

export function StatusMark({ state, className }: { state: MarkState; className?: string }) {
  const fill = (solid: boolean) => ({ fill: solid ? 'currentColor' : 'none', stroke: 'currentColor', strokeWidth: 12, strokeLinejoin: 'round' as const });
  return (
    <svg className={className ? `s-mark ${className}` : 's-mark'} viewBox="0 0 256 256" aria-hidden="true" focusable="false" data-state={state}>
      <path d={UPPER} {...fill(state !== 'outline')} />
      <path d={LOWER} {...fill(state === 'solid')} />
    </svg>
  );
}

import { contentIcon } from '../../site/content-icons';

/** Decorative icon by lucide kebab-case name from the content files; unknown names get a neutral fallback. */
export function ContentIcon({ name, className }: { name: string; className?: string }) {
  const Cmp = contentIcon(name);
  return <Cmp className={className ? `s-icon ${className}` : 's-icon'} aria-hidden="true" focusable="false" strokeWidth={1.75} />;
}

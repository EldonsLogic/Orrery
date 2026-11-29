import { usePreferences } from './preferences';

/** The Seshna mark, in the dark-theme colour when the dark theme is on. Decorative. */
export function Mark({ size, className }: { size: number; className?: string }) {
  const theme = usePreferences(s => s.theme);
  return <img className={className} src={theme === 'dark' ? '/brand/seshna-mark-dark.svg' : '/brand/seshna-mark.svg'} alt="" width={size} height={size}/>;
}

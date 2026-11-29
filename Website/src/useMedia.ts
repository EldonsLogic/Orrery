import { useEffect, useState } from 'react';

/** True while the media query matches. */
export function useMedia(query: string) {
  const [match, setMatch] = useState(() => matchMedia(query).matches);
  useEffect(() => { const list = matchMedia(query), on = () => setMatch(list.matches); on(); list.addEventListener('change', on); return () => list.removeEventListener('change', on); }, [query]);
  return match;
}

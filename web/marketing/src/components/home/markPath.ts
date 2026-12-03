let promise: Promise<string> | undefined;

/** Read the supplied, unmodified master mark once (copied from docs/brand/logo at build); no hand-built geometry. */
export function loadMark(): Promise<string> {
  return (promise ??= fetch('/brand/mark-primary.svg')
    .then((response) => {
      if (!response.ok) throw new Error('Brand asset unavailable');
      return response.text();
    })
    .then((svg) => {
      const path = new DOMParser().parseFromString(svg, 'image/svg+xml').querySelector('path')?.getAttribute('d');
      if (!path) throw new Error('Brand path unavailable');
      return path;
    })
    .catch((error) => {
      promise = undefined;
      throw error;
    }));
}

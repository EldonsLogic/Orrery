import { onlineDemo } from '../lib/live';

/**
 * The address of a list, or of `page` in it: a record id, `new`, `import` or `export`. The product has one built page for each.
 * The online judge demo (WEB-062) is a static export whose record types and ids are known only from the judge's own plan, so there
 * one page, `/records/`, reads them from its address: a reload, a bookmark and the back button work on any plain file server.
 */
export const recordHref = (entity: string, page = ''): string =>
  onlineDemo()
    ? `/records/?${new URLSearchParams(page ? { type: entity, id: page } : { type: entity }).toString()}`
    : `/records/${entity}/${page ? `${encodeURIComponent(page)}/` : ''}`;

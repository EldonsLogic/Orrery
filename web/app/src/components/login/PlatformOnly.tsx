'use client';

import { useEffect, useState, type ReactNode } from 'react';
import { tenantFromLocation } from './host';

/**
 * Renders its children on the untenanted host only (the platform lockup). Nothing in the prebuilt HTML, which cannot
 * know the host, and nothing on a tenant host.
 */
export function PlatformOnly({ children }: { children: ReactNode }) {
  const [platform, setPlatform] = useState(false);
  useEffect(() => setPlatform(tenantFromLocation(window.location) === null), []);
  return platform ? <>{children}</> : null;
}

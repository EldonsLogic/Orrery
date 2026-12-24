'use client';

import { createContext } from 'react';

/** A screen with its own inline Ask field reports whether it is in view, so the shell's phone dock does not repeat it.
 * A page with a form that must be seen whole (the owner's decision) uses it too: the dock is away while that form is open. */
export const InlineAskContext = createContext<(inView: boolean) => void>(() => {});

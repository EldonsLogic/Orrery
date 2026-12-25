// Marketing: fully static, no customer data (ADR-0022).
import { liveSlugs } from './scripts/legal-gate.mjs';

/** @type {import('next').NextConfig} */
export default {
  output: 'export',
  trailingSlash: true,
  env: { LIVE_LEGAL: liveSlugs().join(',') }, // the legal pages a lawyer checked and a founder switched on
  reactStrictMode: true,
  agentRules: false, // do not generate an AGENTS.md; the repo root AGENTS.md is the only one
};

import { defineConfig } from 'cf/config';
import * as entrypoint from './src/index.ts' with { type: 'cf-worker' };

// Configure DISCORD_WEBHOOK_URL as a Cloudflare Worker secret after deploy.
// Never store the Discord webhook URL in this file or in source control.
export default defineConfig({
  worker: {
    name: 'sona-feedback',
    entrypoint,
    compatibilityDate: '2026-12-21',
    compatibilityFlags: ['nodejs_compat'],
    workersDev: true,
    observability: {
      enabled: true,
      redactQueryString: true,
      logs: {
        enabled: true,
        headSamplingRate: 1,
        invocationLogs: false,
      },
      traces: {
        enabled: true,
        headSamplingRate: 0.1,
      },
    },
  },
});

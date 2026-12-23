import type { NextConfig } from 'next'

// Sur toute réponse, fichiers statiques et refus compris ; la CSP (nonce) est posée par src/proxy.ts.
const ENTETES = {
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'same-origin',
  'X-Frame-Options': 'DENY',
  'Cross-Origin-Opener-Policy': 'same-origin',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
}

process.env.NEXT_TELEMETRY_DISABLED = '1' // sur l'ordinateur comme sur la plateforme

export default {
  output: 'standalone',
  // L'app s'arrête à son dossier, même si un dossier parent contient un package-lock.json.
  outputFileTracingRoot: import.meta.dirname,
  turbopack: { root: import.meta.dirname },
  poweredByHeader: false,
  productionBrowserSourceMaps: false,
  agentRules: false, // ni AGENTS.md écrit par Next : les consignes viennent du socle
  images: { unoptimized: true }, // ni sharp, ni écriture dans .next/cache
  // forbidden() ; disque en lecture seule ; pas de consignes de mise à jour écrites pour Claude
  experimental: {
    authInterrupts: true,
    isrFlushToDisk: false,
    agentUpgrade: false,
    serverActions: { bodySizeLimit: '4mb' }, // 2 000 lignes collées, et celles que l'action vient de refuser
  },
  outputFileTracingExcludes: { '*': ['node_modules/@img/**', 'node_modules/sharp/**', 'node_modules/typescript/**'] },
  outputFileTracingIncludes: { '*': ['./migrations/**'] },
  headers: () =>
    Promise.resolve([
      { source: '/:chemin*', headers: Object.entries(ENTETES).map(([key, value]) => ({ key, value })) },
    ]),
} satisfies NextConfig

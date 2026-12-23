import Link from 'next/link'
import type { ReactNode } from 'react'

/** Lien interne, sans préchargement : une page n'est calculée que si la personne clique. */
export function Lien({ vers, children }: { vers: `/${string}`; children: ReactNode }) {
  return (
    <Link href={vers} prefetch={false}>
      {children}
    </Link>
  )
}

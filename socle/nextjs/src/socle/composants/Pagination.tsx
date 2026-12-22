import { Lien } from '#ui/Lien'

interface Proprietes {
  vers: `/${string}`
  numero: number
  parPage: number
  total: number
  /** À donner quand la page a des filtres (?statut=…) : ils sont gardés d'une page à l'autre. */
  recherche?: URLSearchParams
}

/** Sous une liste lue par `.limit(parPage).offset((numero - 1) * parPage)`. Rien si tout tient sur une page. */
export function Pagination({ vers, numero, parPage, total, recherche }: Proprietes) {
  const derniere = Math.ceil(total / parPage)
  if (derniere <= 1) return null
  const page = (n: number) => {
    const suite = new URLSearchParams(recherche)
    suite.set('page', String(n))
    return `${vers}?${suite}` as const
  }
  return (
    <p>
      {numero > 1 && <Lien vers={page(numero - 1)}>Page précédente</Lien>} Page {numero} sur {derniere}{' '}
      {numero < derniere && <Lien vers={page(numero + 1)}>Page suivante</Lien>}
    </p>
  )
}

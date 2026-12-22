import { euros } from '#metier/services/montants'
import { NOMS } from '#metier/services/demandes'
import type { Demande } from '#metier/schema/demandes'
import { Lien } from '#ui/Lien'
import styles from './ListeDemandes.module.css'

interface Resume extends Pick<Demande, 'id' | 'titre' | 'statut'> {
  total: string | null
}

export function ListeDemandes({ demandes }: { demandes: readonly Resume[] }) {
  if (demandes.length === 0) return <p>Aucune demande pour l’instant.</p>
  return (
    <table className={styles.liste}>
      <thead>
        <tr>
          <th>Titre</th>
          <th>Total</th>
          <th>État</th>
        </tr>
      </thead>
      <tbody>
        {demandes.map((d) => (
          <tr key={d.id}>
            <td>
              <Lien vers={`/demandes/${d.id}`}>{d.titre}</Lien>
            </td>
            <td>{euros(Number(d.total))}</td>
            <td>{NOMS[d.statut]}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

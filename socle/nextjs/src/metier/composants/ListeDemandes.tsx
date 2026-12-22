import { euros } from '#metier/services/montants'
import type { Demande } from '#metier/schema/demandes'
import { Lien } from '#ui/Lien'
import styles from './ListeDemandes.module.css'

export function ListeDemandes({ demandes }: { demandes: readonly Demande[] }) {
  if (demandes.length === 0) return <p>Aucune demande pour l’instant.</p>
  return (
    <table className={styles.liste}>
      <thead>
        <tr>
          <th>Titre</th>
          <th>Montant</th>
          <th>État</th>
        </tr>
      </thead>
      <tbody>
        {demandes.map((d) => (
          <tr key={d.id}>
            <td>
              <Lien vers={`/demandes/${d.id}`}>{d.titre}</Lien>
            </td>
            <td>{euros(d.montantCentimes)}</td>
            <td>{d.close ? 'Close' : 'En cours'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

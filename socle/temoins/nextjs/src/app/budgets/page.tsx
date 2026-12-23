import { listerBudgets } from '#metier/depots/budgets'
import { euros } from '#metier/services/montants'
import { page } from '#socle/proteger'
import { Lien } from '#ui/Lien'

export default page({}, ({ moi, base }) => (
  <>
    <h1>Budgets</h1>
    <ul>
      {listerBudgets(base).map((b) => (
        <li key={b.id}>
          {b.libelle} : {euros(b.plafondCentimes)}
        </li>
      ))}
    </ul>
    {moi.roles.has('acheteur') && (
      <p>
        <Lien vers="/budgets/nouveau">Nouveau budget</Lien> ·{' '}
        <Lien vers="/budgets/import">Reprendre des budgets d’Excel</Lien>
      </p>
    )}
  </>
))

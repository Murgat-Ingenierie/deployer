import { depenses } from '#metier/depots/budgets'
import { euros } from '#metier/services/montants'
import { page } from '#socle/proteger'

export default page({ role: 'compta' }, ({ base }) => (
  <>
    <h1>Dépenses par budget</h1>
    <ul>
      {depenses(base).map((d) => (
        <li key={d.id}>
          {d.libelle} : {euros(Number(d.total))} en {d.nombre} ligne(s)
        </li>
      ))}
    </ul>
  </>
))

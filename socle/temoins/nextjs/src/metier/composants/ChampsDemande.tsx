import type { Budget } from '#metier/schema/budgets'
import type { Demande } from '#metier/schema/demandes'
import { Champ } from '#ui/Formulaire'

/** Les champs d'une demande : à remplir, ou remplis quand on la modifie. */
export function ChampsDemande({ budgets, demande }: { budgets: readonly Budget[]; demande?: Demande }) {
  return (
    <>
      <Champ nom="titre" libelle="Titre" defaultValue={demande?.titre} required />
      <Champ nom="budget" libelle="Budget" balise="select" defaultValue={demande?.budget ?? ''}>
        <option value="">Sans budget</option>
        {budgets.map((b) => (
          <option key={b.id} value={b.id}>
            {b.libelle}
          </option>
        ))}
      </Champ>
    </>
  )
}

import { budgets } from '#metier/schema/budgets'
import { demandes } from '#metier/schema/demandes'
import { lignes } from '#metier/schema/lignes'
import type { Base } from '#socle/proteger'

/** Une fiche fictive par table privée, appelée pour n = 1 à 300 et pour deux personnes. Tout texte d'une table
 *  privée porte `marque`, qui n'appartient qu'à une personne ; une table commune ne la reçoit jamais. */
export function generer(base: Base, marque: string, n: number): void {
  if (n <= 3)
    base
      .insert(budgets)
      .values({ libelle: `Budget ${n}`, plafondCentimes: 500_000 })
      .run()
  const budget = base.select().from(budgets).limit(1).get()?.id ?? null
  const id = crypto.randomUUID()
  base
    .insert(demandes)
    .values({ id, titre: `Demande ${marque}`, budget })
    .run()
  base
    .insert(lignes)
    .values({ demande: id, libelle: `Ligne ${marque}`, montantCentimes: n * 1000 })
    .run()
}

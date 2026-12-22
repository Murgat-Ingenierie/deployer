import { demandes } from '#metier/schema/demandes'
import type { Base } from '#socle/proteger'

/** Une fiche fictive par table, appelée pour n = 1 à 300 et pour deux personnes. Tout texte d'une table privée
 *  porte `marque`, qui n'appartient qu'à une personne ; une table commune ne la reçoit jamais. */
export function generer(base: Base, marque: string, n: number): void {
  base
    .insert(demandes)
    .values({ titre: `Demande ${marque}`, montantCentimes: n * 1000 })
    .run()
}

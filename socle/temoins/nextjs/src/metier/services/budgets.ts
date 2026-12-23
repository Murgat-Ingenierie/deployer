import type { z } from 'zod'
import { ajouterBudget, budgetNomme } from '#metier/depots/budgets'
import type { formBudget } from '#metier/formulaires/budgets'
import type { Base } from '#socle/proteger'

/** Rend la raison du refus, ou rien si le budget est créé. */
export function creerBudget(base: Base, { libelle, plafond }: z.output<typeof formBudget>): string | undefined {
  if (budgetNomme(base, libelle)) return 'Un budget porte déjà ce nom.'
  ajouterBudget(base, { libelle, plafondCentimes: Math.round(plafond * 100) })
  return undefined
}

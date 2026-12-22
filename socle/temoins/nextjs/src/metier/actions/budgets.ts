'use server'
import { formBudget } from '#metier/formulaires/budgets'
import { creerBudget } from '#metier/services/budgets'
import { action } from '#socle/proteger'

export const creer = action({ role: 'acheteur', formulaire: formBudget }, (donnees, { base }) => {
  const refus = creerBudget(base, donnees)
  return refus ? { refus } : { vers: '/budgets' }
})

'use server'
import { formBudget, formImport } from '#metier/formulaires/budgets'
import { creerBudget, importerBudgets } from '#metier/services/budgets'
import { action } from '#socle/proteger'

export const creer = action({ role: 'acheteur', formulaire: formBudget }, (donnees, { base }) => {
  const refus = creerBudget(base, donnees)
  return refus ? { refus } : { vers: '/budgets' }
})

export const importer = action({ role: 'acheteur', formulaire: formImport }, (donnees, { base }) => {
  const refus = importerBudgets(base, donnees)
  return refus ? { refus } : { vers: '/budgets' }
})

import { acces } from '#socle/acces'

export const ACCES = acces({
  admins: ['direction@temoin.test'],
  roles: {
    valideur: { description: 'Voit toutes les demandes et décide', personnes: ['chef@temoin.test'] },
    compta: {
      description: 'Voit toutes les demandes et leur synthèse',
      personnes: ['compta@temoin.test', 'chef@temoin.test'],
    },
    acheteur: { description: 'Tient les budgets', personnes: ['achats@temoin.test'] },
  },
  voirTout: { demandes: ['valideur', 'compta'], lignes: ['valideur', 'compta'] },
  ecrireCommun: { budgets: ['acheteur'] },
})

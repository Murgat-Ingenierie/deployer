/** Nom affiché et menu de l'app. */
export const APP = {
  titre: 'Demandes de dépense',
  menu: [
    { nom: 'Demandes', vers: '/' },
    { nom: 'Nouvelle demande', vers: '/demandes/nouvelle' },
    { nom: 'Budgets', vers: '/budgets' },
  ],
} as const

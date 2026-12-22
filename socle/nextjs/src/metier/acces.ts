import { acces } from '#socle/acces'

// Un rôle s'écrit : valideur: { description: 'Valide les demandes', personnes: ['prenom.nom@entreprise.fr'] }
export const ACCES = acces({
  admins: [],
  roles: {},
  voirTout: {},
  ecrireCommun: {},
})

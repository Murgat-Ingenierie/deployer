'use server'
import { formCloture, formDemande } from '#metier/formulaires/demandes'
import { cloreDemande, creerDemande } from '#metier/services/demandes'
import { action } from '#socle/proteger'

export const creer = action({ formulaire: formDemande }, (donnees, { base }) => ({
  vers: `/demandes/${creerDemande(base, donnees)}`,
}))

export const clore = action({ formulaire: formCloture }, ({ id }, { base }) => {
  const refus = cloreDemande(base, id)
  return refus ? { refus } : {}
})

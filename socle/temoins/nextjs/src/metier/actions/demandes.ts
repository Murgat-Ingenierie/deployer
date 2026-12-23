'use server'
import { formDecision, formDemande, formLigne, formModification, formSuppression } from '#metier/formulaires/demandes'
import { creerDemande, decider, detailler, modifierDemande, supprimer } from '#metier/services/demandes'
import { action } from '#socle/proteger'

const rendre = (refus: string | undefined, vers?: `/${string}`) => (refus ? { refus } : vers ? { vers } : {})

export const creer = action({ formulaire: formDemande }, (donnees, { base }) => ({
  vers: `/demandes/${creerDemande(base, donnees)}`,
}))

export const corriger = action({ formulaire: formModification }, (donnees, { moi, base }) =>
  rendre(modifierDemande(base, moi, donnees), `/demandes/${donnees.id}`),
)

export const ajouterLigne = action({ formulaire: formLigne }, (donnees, { moi, base }) =>
  rendre(detailler(base, moi, donnees)),
)

export const retirer = action({ formulaire: formSuppression }, ({ id }, { moi, base }) =>
  rendre(supprimer(base, moi, id), '/'),
)

export const trancher = action({ role: 'valideur', formulaire: formDecision }, (donnees, { base }) =>
  rendre(decider(base, donnees)),
)

import type { z } from 'zod'
import { ajouter, ajouterLigne, effacer, modifier, obtenir } from '#metier/depots/demandes'
import type { formDecision, formDemande, formLigne, formModification } from '#metier/formulaires/demandes'
import type { Statut } from '#metier/schema/demandes'
import type { Base, Moi } from '#socle/proteger'

export const NOMS = {
  attente: 'En attente',
  validee: 'Validée',
  refusee: 'Refusée',
} as const satisfies Record<Statut, string>

/** Le statut demandé par l'adresse (?statut=…), ou rien : toutes les demandes. */
export const lireStatut = (texte: string | null): Statut | undefined =>
  texte === 'attente' || texte === 'validee' || texte === 'refusee' ? texte : undefined

export function creerDemande(base: Base, saisie: z.output<typeof formDemande>): string {
  return ajouter(base, saisie)
}

/** Chaque fonction qui suit rend la raison du refus, ou rien si c'est fait. Seul son auteur change une demande, et
 *  seulement tant qu'elle attend. */
function refus(base: Base, moi: Moi, id: string): string | undefined {
  const demande = obtenir(base, id)
  if (demande?.proprietaire !== moi.email) return 'Cette demande n’est pas à toi.'
  return demande.statut === 'attente' ? undefined : 'Cette demande est déjà décidée.'
}

export function modifierDemande(base: Base, moi: Moi, saisie: z.output<typeof formModification>): string | undefined {
  const { id, ...valeurs } = saisie
  const raison = refus(base, moi, id)
  if (!raison) modifier(base, id, valeurs)
  return raison
}

export function detailler(base: Base, moi: Moi, saisie: z.output<typeof formLigne>): string | undefined {
  const { demande, libelle, montant } = saisie
  const raison = refus(base, moi, demande)
  if (!raison) ajouterLigne(base, { demande, libelle, montantCentimes: Math.round(montant * 100) })
  return raison
}

export function supprimer(base: Base, moi: Moi, id: string): string | undefined {
  const raison = refus(base, moi, id)
  if (!raison) effacer(base, id)
  return raison
}

export function decider(base: Base, { id, decision }: z.output<typeof formDecision>): string | undefined {
  if (obtenir(base, id)?.statut !== 'attente') return 'Cette demande n’est plus à décider.'
  modifier(base, id, { statut: decision })
  return undefined
}

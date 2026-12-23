import type { z } from 'zod'
import { ajouter, marquerClose, obtenir } from '#metier/depots/demandes'
import type { formDemande } from '#metier/formulaires/demandes'
import type { Base } from '#socle/proteger'

export function creerDemande(base: Base, { titre, montant }: z.output<typeof formDemande>): string {
  return ajouter(base, { titre, montantCentimes: Math.round(montant * 100) })
}

/** Rend la raison du refus, ou rien si la demande est close. */
export function cloreDemande(base: Base, id: string): string | undefined {
  const demande = obtenir(base, id)
  if (!demande) return 'Cette demande n’existe pas.'
  if (demande.close) return 'Cette demande est déjà close.'
  marquerClose(base, id)
  return undefined
}

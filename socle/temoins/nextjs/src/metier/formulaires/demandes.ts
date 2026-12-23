import { z } from 'zod'

export const formDemande = z.object({
  titre: z.string().trim().min(3, 'Trois lettres au moins').max(120, '120 lettres au plus'),
  budget: z.union([z.uuid(), z.literal('')], 'Un budget de la liste').transform((id) => id || null),
})
export const formModification = formDemande.extend({ id: z.uuid() })
export const formLigne = z.object({
  demande: z.uuid(),
  libelle: z.string().trim().min(2, 'Deux lettres au moins').max(120, '120 lettres au plus'),
  montant: z.coerce.number('Un montant en euros').positive('Un montant positif').max(1_000_000, 'Un million au plus'),
})
export const formDecision = z.object({ id: z.uuid(), decision: z.enum(['validee', 'refusee']) })
export const formSuppression = z.object({ id: z.uuid() })

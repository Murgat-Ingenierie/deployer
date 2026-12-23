import { z } from 'zod'

export const formDemande = z.object({
  titre: z.string().trim().min(3, 'Trois lettres au moins').max(120, '120 lettres au plus'),
  montant: z.coerce.number('Un montant en euros').positive('Un montant positif').max(1_000_000, 'Un million au plus'),
})
export const formCloture = z.object({ id: z.uuid() })

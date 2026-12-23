import { z } from 'zod'
import { collage, nombre } from '#socle/collage'

export const formBudget = z.object({
  libelle: z.string().trim().min(3, 'Trois lettres au moins').max(80, '80 lettres au plus'),
  plafond: z.coerce.number('Un montant en euros').positive('Un montant positif').max(1_000_000, 'Un million au plus'),
})
const ligneBudget = formBudget.extend({ plafond: z.preprocess(nombre, formBudget.shape.plafond) })
export const formImport = z.object({ lignes: collage(ligneBudget) })

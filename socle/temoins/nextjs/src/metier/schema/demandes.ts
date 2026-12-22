import { index, text } from 'drizzle-orm/sqlite-core'
import { budgets } from '#metier/schema/budgets'
import { tablePrivee } from '#socle/schema'

export const STATUTS = ['attente', 'validee', 'refusee'] as const
export type Statut = (typeof STATUTS)[number]

export const demandes = tablePrivee(
  'demandes',
  {
    titre: text().notNull(),
    statut: text({ enum: STATUTS }).notNull().default('attente'),
    budget: text().references(() => budgets.id),
  },
  (t) => [index('demandes_budget').on(t.budget)],
)
export type Demande = typeof demandes.$inferSelect

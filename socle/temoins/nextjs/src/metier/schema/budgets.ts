import { integer, text } from 'drizzle-orm/sqlite-core'
import { tableCommune } from '#socle/schema'

export const budgets = tableCommune('budgets', {
  libelle: text().notNull(),
  plafondCentimes: integer().notNull(),
})
export type Budget = typeof budgets.$inferSelect

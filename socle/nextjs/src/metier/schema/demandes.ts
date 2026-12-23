import { integer, text } from 'drizzle-orm/sqlite-core'
import { tablePrivee } from '#socle/schema'

export const demandes = tablePrivee('demandes', {
  titre: text().notNull(),
  montantCentimes: integer().notNull(),
  close: integer({ mode: 'boolean' }).notNull().default(false),
})
export type Demande = typeof demandes.$inferSelect

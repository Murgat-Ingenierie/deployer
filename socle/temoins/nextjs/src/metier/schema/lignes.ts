import { index, integer, text } from 'drizzle-orm/sqlite-core'
import { demandes } from '#metier/schema/demandes'
import { tablePrivee } from '#socle/schema'

/** Les dépenses d'une demande : effacées avec elle. */
export const lignes = tablePrivee(
  'lignes',
  {
    demande: text()
      .notNull()
      .references(() => demandes.id, { onDelete: 'cascade' }),
    libelle: text().notNull(),
    montantCentimes: integer().notNull(),
  },
  (t) => [index('lignes_demande').on(t.demande)],
)
export type Ligne = typeof lignes.$inferSelect

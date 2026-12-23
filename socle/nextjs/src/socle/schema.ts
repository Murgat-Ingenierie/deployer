import {
  index,
  integer,
  sqliteTable,
  text,
  type SQLiteColumnBuilderBase,
  type SQLiteTableExtraConfigValue,
} from 'drizzle-orm/sqlite-core'
import type { BuildColumns } from 'drizzle-orm'

// Colonnes tenues par le socle : ce que le code y met est ignoré, la base impose la vraie valeur (base.ts).
const socle = () => ({
  id: text()
    .primaryKey()
    .$defaultFn(() => crypto.randomUUID()),
  creeLe: integer({ mode: 'timestamp_ms' })
    .notNull()
    .$defaultFn(() => new Date()),
  modifieLe: integer({ mode: 'timestamp_ms' })
    .notNull()
    .$defaultFn(() => new Date()),
})
const personne = () =>
  text()
    .notNull()
    .$defaultFn(() => '')

type Colonnes = Record<string, SQLiteColumnBuilderBase>
/** Index et contraintes de la table, au besoin : `(t) => [index('lignes_demande').on(t.demande)]`. */
type Index<N extends string, C extends Colonnes> = (t: BuildColumns<N, C, 'sqlite'>) => SQLiteTableExtraConfigValue[]

/** Table dont chaque fiche appartient à qui l'a créée : personne d'autre ne la voit (sauf voirTout). */
export const tablePrivee = <N extends string, C extends Colonnes>(nom: N, colonnes: C, autres?: Index<N, C>) =>
  sqliteTable(nom, { ...socle(), proprietaire: personne(), ...colonnes }, (t) => [
    index(`${nom}_proprietaire`).on(t.proprietaire, t.creeLe),
    ...(autres?.(t) ?? []),
  ])

/** Table visible par toutes les personnes de l'app, écrite par les seuls rôles de ecrireCommun. */
export const tableCommune = <N extends string, C extends Colonnes>(nom: N, colonnes: C, autres?: Index<N, C>) =>
  sqliteTable(nom, { ...socle(), creePar: personne(), ...colonnes }, (t) => autres?.(t) ?? [])

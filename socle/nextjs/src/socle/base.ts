import 'server-only'
import { BetterSQLiteSession } from 'drizzle-orm/better-sqlite3/session'
import { BaseSQLiteDatabase, SQLiteSyncDialect } from 'drizzle-orm/sqlite-core'
import { DatabaseSync, constants as c, type SQLInputValue } from 'node:sqlite'
import { ACCES } from '#metier/acces'
import type { Moi, Role } from '#socle/identite'
import { FICHIER_BASE } from '#socle/reglages'

// La portée est tenue par SQLite, pas par le code de l'app. Sur chaque connexion, une vue temporaire porte
// le nom de chaque table et n'en montre que les lignes permises ; un autorisateur refuse tout accès qui ne
// passe pas par elle. Une requête oubliée, une jointure ou du SQL écrit à la main n'y échappent donc pas.

export type Base = Omit<BaseSQLiteDatabase<'sync', unknown>, 'transaction' | '$client'>
export class TropDeLignes extends Error {}
export class Interdit extends Error {}

const LIGNES_MAX = 500
const SECRET = crypto.randomUUID()
interface Table {
  nom: string
  colonnes: string[]
  personne: 'proprietaire' | 'creePar'
  liens: { colonne: string; vers: string; cle: string }[]
}
interface Connexion {
  sqlite: DatabaseSync
  email: string
}

const q = (nom: string) => `"${nom.replaceAll('"', '""')}"`
const MAINTENANT = "CAST(unixepoch('subsec') * 1000 AS INTEGER)"
const TENUES = new Set(['id', 'proprietaire', 'creePar', 'creeLe', 'modifieLe'])

function vues({ nom, colonnes, personne, liens }: Table, ouvert: boolean, ecriture: boolean): string {
  const commune = personne === 'creePar'
  // « >= '' », toujours vrai : sans colonne lue, SQLite attribuerait count(*) à la requête et non à la vue.
  const visible = commune || ouvert ? `${personne} >= ''` : 'proprietaire = moi()'
  const vue =
    `CREATE TEMP VIEW ${q(SECRET + nom)} AS SELECT * FROM main.${q(nom)} WHERE ${visible};` +
    `CREATE TEMP VIEW ${q(nom)} AS SELECT * FROM temp.${q(SECRET + nom)};`
  if (!ecriture) return vue
  const valeur = (col: string) =>
    col === personne ? 'moi()' : col === 'creeLe' || col === 'modifieLe' ? MAINTENANT : `new.${q(col)}`
  const libres = colonnes.filter((col) => !TENUES.has(col)).map((col) => `${q(col)} = new.${q(col)}, `)
  // Une fiche ne se rattache qu'à une fiche que la personne voit : la vue du parent répond, pas la vraie table.
  const visibles = liens
    .map(
      ({ colonne, vers, cle }) =>
        `SELECT RAISE(ABORT, 'interdit : fiche liée introuvable') WHERE new.${q(colonne)} IS NOT NULL AND NOT EXISTS (SELECT 1 FROM temp.${q(vers)} WHERE ${q(cle)} = new.${q(colonne)}); `,
    )
    .join('')
  const actes = {
    INSERT: `${visibles}INSERT INTO main.${q(nom)} (${colonnes.map(q).join(', ')}) VALUES (${colonnes.map(valeur).join(', ')})`,
    UPDATE: `${visibles}UPDATE main.${q(nom)} SET ${libres.join('')}modifieLe = ${MAINTENANT} WHERE id = old.id`,
    DELETE: `DELETE FROM main.${q(nom)} WHERE id = old.id`,
  }
  const refus = `SELECT RAISE(ABORT, 'interdit : seuls les rôles de ecrireCommun écrivent ${nom.replaceAll("'", "''")}')`
  return (
    vue +
    Object.entries(actes)
      .map(
        ([acte, sql]) =>
          `CREATE TEMP TRIGGER ${q(`${SECRET}${nom}_${acte}`)} INSTEAD OF ${acte} ON ${q(nom)} BEGIN ${commune && !ouvert ? refus : sql}; END;`,
      )
      .join('')
  )
}

const LECTURES = new Set([c.SQLITE_SELECT, c.SQLITE_FUNCTION, c.SQLITE_RECURSIVE])
const ECRITURES = new Set([c.SQLITE_INSERT, c.SQLITE_UPDATE, c.SQLITE_DELETE])

/** Un par requête. `via` : la vue ou le déclencheur qui fait l'accès, mais aussi le nom d'un WITH, que l'app choisit.
 *  Ceux du socle ont donc un nom qu'elle ne peut pas deviner. */
function autorisateur() {
  let suite = false // onDelete d'un lien : SQLite le joue sans nom, mais toujours après l'écriture d'un déclencheur
  return (action: number, table: string | null, colonne: string | null, base: string | null, via: string | null) => {
    const socle = via?.startsWith(SECRET) ?? false
    const lit = action === c.SQLITE_READ
    const ecrit = ECRITURES.has(action)
    suite ||= socle && ecrit
    const permis =
      socle ||
      LECTURES.has(action) ||
      (base === 'temp' && (lit || ecrit) && !table?.startsWith('sqlite_')) ||
      (suite && via === null && (ecrit || (lit && estLien(table, colonne))))
    return permis ? c.SQLITE_OK : c.SQLITE_DENY
  }
}
const estLien = (table: string | null, colonne: string | null) =>
  tables?.some(({ nom, liens }) =>
    liens.some((l) => (nom === table && l.colonne === colonne) || (l.vers === table && l.cle === colonne)),
  )

let tables: Table[] | undefined
export function lireTables(sqlite: DatabaseSync): Table[] {
  const noms = sqlite
    .prepare(
      "SELECT name FROM main.sqlite_schema WHERE type = 'table' AND name NOT GLOB 'sqlite_*' AND name <> '_migrations'",
    )
    .all()
  return noms.map(({ name }) => {
    const nom = String(name)
    const colonnes = sqlite
      .prepare('SELECT name FROM pragma_table_info(?)')
      .all(nom)
      .map((l) => String(l.name))
    const personne = (['proprietaire', 'creePar'] as const).find((p) => colonnes.includes(p))
    if (!personne) throw new Error(`table « ${nom} » : ni tablePrivee ni tableCommune (socle/schema)`)
    const liens = sqlite
      .prepare(`SELECT "from" AS colonne, "table" AS vers, coalesce("to", 'id') AS cle FROM pragma_foreign_key_list(?)`)
      .all(nom)
      .map((l) => ({ colonne: String(l.colonne), vers: String(l.vers), cle: String(l.cle) }))
    return { nom, colonnes, personne, liens }
  })
}

const connexions = new Map<string, Connexion>()
/** Une connexion par mode et par jeu de tables ouvertes : quelques-unes au plus, partagées entre personnes. */
function connexion(moi: Moi, mode: 'lecture' | 'ecriture'): Connexion {
  const a = (roles: readonly Role[] = []) => moi.admin || roles.some((r) => moi.roles.has(r))
  if (!tables) {
    const sqlite = new DatabaseSync(FICHIER_BASE, { readOnly: true })
    tables = lireTables(sqlite)
    sqlite.close()
  }
  const ouvertes = tables.map((t) => a((t.personne === 'creePar' ? ACCES.ecrireCommun : ACCES.voirTout)[t.nom]))
  const cle = mode + ouvertes.join()
  let trouvee = connexions.get(cle)
  if (!trouvee) {
    const sqlite = new DatabaseSync(FICHIER_BASE, { readOnly: mode === 'lecture', timeout: 5000 })
    const neuve = { sqlite, email: '' }
    sqlite.exec(
      'PRAGMA foreign_keys = ON; PRAGMA synchronous = FULL; PRAGMA cache_size = -4000; PRAGMA temp_store = MEMORY',
    )
    sqlite.function('moi', () => neuve.email)
    sqlite.exec(tables.map((t, i) => vues(t, ouvertes[i] ?? false, mode === 'ecriture')).join('\n'))
    trouvee = neuve
    connexions.set(cle, trouvee)
  }
  return trouvee
}

/** Pour les essais : Windows n'efface pas une base encore ouverte. */
export function fermer(): void {
  for (const { sqlite } of connexions.values()) sqlite.close()
  connexions.clear()
}

const dialecte = new SQLiteSyncDialect()
// « INSERT OR REPLACE » efface la fiche qui gêne, même celle d'une autre personne, sans rien demander à la vue.
const REPLACE = /(?<!")\breplace\b(?!\s*\()/i // la fonction replace(…) reste permise

// node:sqlite sous la forme attendue par drizzle. La personne est posée juste avant chaque requête, dans le
// même appel synchrone : une connexion partagée ne sert jamais une autre personne.
function base(moi: Moi, cible: Connexion): Base {
  const { sqlite } = cible
  const executer = <T>(faire: () => T): T => {
    cible.email = moi.email
    return faire()
  }
  const client = {
    prepare(sql: string) {
      if (REPLACE.test(sql)) throw new Error('REPLACE est interdit : lis la fiche, puis ajoute-la ou modifie-la')
      sqlite.setAuthorizer(autorisateur())
      const requete = sqlite.prepare(sql)
      const lire = {
        run: (...v: SQLInputValue[]) => executer(() => requete.run(...v)),
        get: (...v: SQLInputValue[]) => executer(() => requete.get(...v)),
        all: (...v: SQLInputValue[]) => {
          const lignes = executer(() => requete.all(...v))
          if (lignes.length > LIGNES_MAX)
            throw new TropDeLignes(`plus de ${LIGNES_MAX} lignes lues : pagine (limit/offset) ou agrège (count, sum)`)
          return lignes
        },
        raw: () => (requete.setReturnArrays(true), lire),
      }
      return lire
    },
  }
  return new BaseSQLiteDatabase('sync', dialecte, new BetterSQLiteSession(client, dialecte, undefined), undefined)
}

/** Base en lecture seule, à la portée de la personne : une page n'écrit jamais. */
export function lecture(moi: Moi): Base {
  return base(moi, connexion(moi, 'lecture'))
}

/** Une transaction : tout est écrit, ou rien si `faire` échoue ou si `refuse` dit oui à ce qu'elle rend. `faire` est
 *  synchrone, donc jamais mêlée à une autre requête. */
export function ecriture<T>(moi: Moi, faire: (base: Base) => T, refuse?: (rendu: T) => unknown): T {
  const cible = connexion(moi, 'ecriture')
  const { sqlite } = cible
  const socle = (sql: string) => {
    sqlite.setAuthorizer(null)
    sqlite.exec(sql)
  }
  socle('BEGIN IMMEDIATE')
  try {
    const rendu = faire(base(moi, cible))
    if (rendu instanceof Promise) throw new Error('une action est synchrone : pas de async')
    socle(refuse?.(rendu) ? 'ROLLBACK' : 'COMMIT')
    return rendu
  } catch (erreur) {
    if (sqlite.isTransaction) socle('ROLLBACK') // disque plein : SQLite a déjà tout annulé
    const detail =
      erreur instanceof Error ? (erreur.cause instanceof Error ? erreur.cause.message : erreur.message) : ''
    throw detail.startsWith('interdit :') ? new Interdit(detail) : erreur
  }
}

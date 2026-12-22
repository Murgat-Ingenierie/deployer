import 'server-only'
import { readMigrationFiles } from 'drizzle-orm/migrator'
import { mkdirSync } from 'node:fs'
import { DatabaseSync, constants as c, type StatementSync } from 'node:sqlite'
import { dirname } from 'node:path'
import { FICHIER_BASE } from '#socle/reglages'

const REFUSES = new Set([
  c.SQLITE_ATTACH,
  c.SQLITE_DETACH,
  c.SQLITE_TRANSACTION,
  c.SQLITE_SAVEPOINT,
  c.SQLITE_CREATE_VTABLE,
  c.SQLITE_CREATE_VIEW,
  c.SQLITE_CREATE_TRIGGER,
  c.SQLITE_CREATE_TEMP_VIEW,
  c.SQLITE_CREATE_TEMP_TRIGGER,
  c.SQLITE_CREATE_TEMP_TABLE,
])
const interne = (table: string | null) => table === null || table.startsWith('sqlite_')

/** Une migration change la forme des tables. Elle ne copie les lignes d'une table que dans son remplacement
 *  (« __new_t », que drizzle-kit écrit pour changer une colonne) : jamais du privé vers du commun. */
function executer(sqlite: DatabaseSync, sql: string): void {
  const lues = new Set<string>()
  const ecrites = new Set<string>()
  const actions = new Set<number>()
  sqlite.setAuthorizer((action, a) => {
    if (REFUSES.has(action)) return c.SQLITE_DENY
    actions.add(action)
    if (action === c.SQLITE_READ && !interne(a)) lues.add(a ?? '')
    if ((action === c.SQLITE_INSERT || action === c.SQLITE_UPDATE) && !interne(a)) ecrites.add(a ?? '')
    return c.SQLITE_OK
  })
  let requete: StatementSync
  try {
    requete = sqlite.prepare(sql)
  } catch (cause) {
    throw new Error(`migration refusée : ${sql.trim().slice(0, 100)}`, { cause })
  } finally {
    sqlite.setAuthorizer(null) // sinon le ROLLBACK qui suit un refus serait refusé aussi
  }
  // SQLite ne prépare que la première instruction : la suite serait oubliée sans un mot.
  if (sql.slice(requete.sourceSQL.length).replace(/--.*/g, '').trim())
    throw new Error('migration refusée : sépare ses instructions par « --> statement-breakpoint »')
  const [cible = 'une nouvelle table'] = ecrites
  const copie = actions.has(c.SQLITE_SELECT) && (ecrites.size > 0 || actions.has(c.SQLITE_CREATE_TABLE))
  if (copie && [...lues].some((t) => cible !== `__new_${t}` && cible !== t))
    throw new Error(`migration refusée : elle recopie des lignes de ${[...lues].join(', ')} dans ${cible}`)
  requete.run()
}

export function migrer(verifier: (sqlite: DatabaseSync) => unknown, dossier = './migrations'): void {
  process.umask(0o077) // la base n’est lisible que par l’app
  mkdirSync(dirname(FICHIER_BASE), { recursive: true })
  const sqlite = new DatabaseSync(FICHIER_BASE, { enableForeignKeyConstraints: false })
  sqlite.exec(
    'PRAGMA journal_mode = WAL; CREATE TABLE IF NOT EXISTS _migrations (hash TEXT PRIMARY KEY, le TEXT DEFAULT CURRENT_TIMESTAMP)',
  )
  const faites = new Set(
    sqlite
      .prepare('SELECT hash FROM _migrations')
      .all()
      .map((l) => l.hash),
  )
  sqlite.exec('BEGIN IMMEDIATE')
  try {
    for (const { sql, hash } of readMigrationFiles({ migrationsFolder: dossier })) {
      if (faites.has(hash)) continue
      for (const instruction of sql)
        if (!/^\s*PRAGMA foreign_keys\s*=\s*(ON|OFF);?\s*$/i.test(instruction)) executer(sqlite, instruction)
      sqlite.prepare('INSERT INTO _migrations (hash) VALUES (?)').run(hash)
    }
    const orphelines = sqlite.prepare('PRAGMA foreign_key_check').all()
    if (orphelines.length > 0) throw new Error(`migration refusée : ${orphelines.length} lien(s) cassé(s)`)
    verifier(sqlite)
    sqlite.exec('COMMIT')
  } catch (erreur) {
    sqlite.exec('ROLLBACK')
    console.error(erreur)
    process.exit(1) // sans cela, Next resterait debout et répondrait 500 à tout
  } finally {
    sqlite.close()
  }
}

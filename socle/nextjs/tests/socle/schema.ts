// Avant de construire : les migrations, jouées sur une base vide, donnent exactement les tables du schéma.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { globSync, mkdtempSync, rmSync } from 'node:fs'
import { DatabaseSync } from 'node:sqlite'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'

const COLONNES = 'name, type, "notnull", dflt_value, pk'
function forme(base: DatabaseSync): unknown {
  const lire = (sql: string, ...valeurs: string[]) => base.prepare(sql).all(...valeurs)
  return lire("SELECT name FROM sqlite_schema WHERE type = 'table' AND name <> '_migrations' ORDER BY 1").map(
    ({ name }) => ({
      name,
      colonnes: lire(`SELECT ${COLONNES} FROM pragma_table_info(?) ORDER BY 1`, String(name)),
      index: lire('SELECT name, "unique" FROM pragma_index_list(?) ORDER BY 1', String(name)),
      liens: lire('SELECT "table", "from", "to", on_delete FROM pragma_foreign_key_list(?) ORDER BY 2', String(name)),
    }),
  )
}

/** Sans index, ouvrir ou effacer la fiche parente relit toute la table des fiches liées. */
const liensSansIndex = (base: DatabaseSync) =>
  base
    .prepare(
      `SELECT t.name || '.' || l."from" AS lien FROM sqlite_schema t, pragma_foreign_key_list(t.name) l
       WHERE NOT EXISTS (SELECT 1 FROM pragma_index_list(t.name) i, pragma_index_info(i.name) c
                         WHERE c.seqno = 0 AND c.name = l."from")`,
    )
    .all()
    .map(({ lien }) => lien)

test('les migrations suivent le schéma (sinon : npm run migration)', async () => {
  const dossier = mkdtempSync(join(tmpdir(), 'schema-'))
  process.env.DATA_DIR = dossier
  try {
    const [{ migrer }, { lireTables }] = await Promise.all([import('#socle/migrations'), import('#socle/base')])
    migrer(lireTables)
    const exporter = ['node_modules/drizzle-kit/bin.cjs', 'export']
    const tables = globSync('src/metier/schema/*.ts')
    const sql = tables.length ? execFileSync(process.execPath, exporter, { encoding: 'utf8' }) : ''
    using voulue = new DatabaseSync(':memory:')
    voulue.exec(sql.slice(sql.search(/^CREATE /m)))
    using obtenue = new DatabaseSync(join(dossier, 'app.db'), { readOnly: true })
    assert.deepEqual(forme(obtenue), forme(voulue))
    assert.deepEqual(
      liensSansIndex(obtenue),
      [],
      'lien sans index : tablePrivee(nom, colonnes, (t) => [index(…).on(…)])',
    )
  } finally {
    rmSync(dossier, { recursive: true, force: true })
  }
})

// La portée tient même contre du SQL écrit à la main : c'est la base qui refuse, pas le code de l'app.
// Base et tables propres à ce test : il vaut pour toute app, quelles que soient les siennes.
import assert from 'node:assert/strict'
import { mkdtempSync, rmSync } from 'node:fs'
import { DatabaseSync } from 'node:sqlite'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, test } from 'node:test'
import { sql } from 'drizzle-orm'
import type { Moi } from '#socle/proteger'
import { moi } from './personnes.ts'

const dossier = mkdtempSync(join(tmpdir(), 'portee-'))
process.env.DATA_DIR = dossier // lu par #socle/base, donc importé après
const { ecriture, fermer, Interdit, lecture, TropDeLignes } = await import('#socle/base')
const { FICHIER_BASE } = await import('#socle/reglages')
const SOCLE = 'id TEXT PRIMARY KEY, creeLe INTEGER NOT NULL, modifieLe INTEGER NOT NULL'
const vraie = new DatabaseSync(FICHIER_BASE)
vraie.exec(`PRAGMA journal_mode = WAL;
  CREATE TABLE t_privee (${SOCLE}, proprietaire TEXT NOT NULL, titre TEXT);
  CREATE TABLE t_liee (${SOCLE}, proprietaire TEXT NOT NULL, parent TEXT REFERENCES t_privee(id) ON DELETE CASCADE);
  CREATE TABLE t_commune (${SOCLE}, creePar TEXT NOT NULL, titre TEXT)`)
after(() => {
  vraie.close()
  fermer()
  rmSync(dossier, { recursive: true, force: true })
})

const anne = moi('anne')
const bob = moi('bob')
const chef = moi('chef', 'admin')
const jouer = (qui: Moi, ...requetes: ReturnType<typeof sql>[]) => {
  ecriture(qui, (base) => {
    for (const requete of requetes) base.run(requete)
  })
}
/** « titre, propriétaire » de la fiche telle que la personne la voit. */
const lire = (qui: Moi, id: string) =>
  lecture(qui).all<{ vue: string }>(sql`SELECT titre || ', ' || proprietaire AS vue FROM t_privee WHERE id = ${id}`)[0]
    ?.vue
const compter = (qui: Moi, table: string) =>
  lecture(qui).get<{ n: number }>(sql`SELECT count(*) AS n FROM ${sql.identifier(table)}`).n
const creer = (id: string, qui = anne) => {
  jouer(qui, sql`INSERT INTO t_privee (id, titre, proprietaire) VALUES (${id}, ${id}, 'pirate@exemple.fr')`)
}

const REFUS = /not authorized|authorization denied|prohibited|within a transaction/

test('la base refuse tout chemin qui évite la vue', () => {
  creer('secret')
  const essais = [
    'SELECT * FROM main.t_privee',
    'SELECT count(*) FROM main.t_privee',
    'WITH x AS (SELECT * FROM main.t_privee) SELECT * FROM x',
    'WITH t_privee AS (SELECT * FROM main.t_privee) SELECT * FROM t_privee',
    'WITH x AS (SELECT sql FROM temp.sqlite_temp_schema) SELECT * FROM x',
    'SELECT 1 FROM t_privee UNION SELECT titre FROM main.t_privee',
    'SELECT (SELECT titre FROM main.t_privee)',
    'SELECT * FROM main.sqlite_schema',
    'SELECT * FROM temp.sqlite_temp_schema',
    "SELECT * FROM pragma_table_info('t_privee')",
    'PRAGMA query_only = OFF',
    "ATTACH '/tmp/x.db' AS x",
    'DROP VIEW temp.t_privee',
    'CREATE TEMP VIEW v AS SELECT * FROM main.t_privee',
    'CREATE TEMP TABLE t (a)',
    'DELETE FROM main.t_privee',
    "UPDATE main.t_privee SET titre = 'x' WHERE id = 'secret'",
    "INSERT INTO main.t_commune SELECT id, 1, 1, 'x', titre FROM main.t_privee",
    'COMMIT',
    'VACUUM',
    'DROP TABLE main.t_privee',
  ]
  for (const texte of essais) {
    assert.throws(() => lecture(bob).all(sql.raw(texte)), REFUS, texte)
    assert.throws(() => ecriture(bob, (base) => base.all(sql.raw(texte))), REFUS, texte)
  }
  creer('à-bob', bob)
  for (const texte of [
    'DELETE FROM t_privee RETURNING (SELECT titre FROM main.t_privee)',
    'DELETE FROM t_privee WHERE id IN (SELECT id FROM main.t_privee)',
    'UPDATE t_privee SET titre = (SELECT titre FROM main.t_privee)',
    "INSERT INTO t_privee (id) VALUES ('x') RETURNING (SELECT count(*) FROM main.t_privee)",
  ])
    assert.throws(() => ecriture(bob, (base) => base.all(sql.raw(texte))), REFUS, texte)
  assert.equal(lire(anne, 'secret'), 'secret, anne@exemple.fr')
})

test('une fiche appartient à qui la crée, et à personne d’autre', () => {
  creer('fiche')
  assert.equal(lire(bob, 'fiche'), undefined)
  jouer(bob, sql`UPDATE t_privee SET titre = 'volé'`, sql`DELETE FROM t_privee`)
  assert.throws(() => {
    jouer(bob, sql`INSERT OR REPLACE INTO t_privee (id, titre) VALUES ('fiche', 'volé')`)
  })
  assert.equal(lire(anne, 'fiche'), 'fiche, anne@exemple.fr')
  assert.deepEqual([compter(bob, 't_privee'), compter(chef, 't_privee')], [0, 2])
  jouer(chef, sql`UPDATE t_privee SET titre = 'vu', proprietaire = 'chef@exemple.fr' WHERE id = 'fiche'`)
  assert.equal(lire(anne, 'fiche'), 'vu, anne@exemple.fr')
})

test('une fiche ne se rattache pas à la fiche d’un autre', () => {
  creer('parent')
  jouer(anne, sql`INSERT INTO t_liee (id, parent) VALUES ('a', 'parent')`)
  jouer(bob, sql`INSERT INTO t_liee (id) VALUES ('b')`)
  assert.throws(() => {
    jouer(bob, sql`INSERT INTO t_liee (id, parent) VALUES ('c', 'parent')`)
  }, Interdit)
  assert.throws(() => {
    jouer(bob, sql`UPDATE t_liee SET parent = 'parent' WHERE id = 'b'`)
  }, Interdit)
  jouer(anne, sql`DELETE FROM t_privee WHERE id = 'parent'`)
  assert.deepEqual([compter(anne, 't_liee'), compter(bob, 't_liee')], [0, 1]) // onDelete suit la fiche effacée
})

test('une table commune se lit par tous et s’écrit par ses rôles', () => {
  const ajout = sql`INSERT INTO t_commune (id, titre) VALUES ('c', 'Siège')`
  assert.throws(() => {
    jouer(bob, ajout)
  }, Interdit)
  jouer(chef, ajout)
  assert.equal(compter(bob, 't_commune'), 1)
  assert.equal(lecture(bob).get<{ creePar: string }>(sql`SELECT creePar FROM t_commune`).creePar, chef.email)
})

test('une page ne peut pas écrire, une action échouée n’écrit rien', () => {
  assert.throws(() => lecture(anne).run(sql`INSERT INTO t_privee (id) VALUES ('page')`))
  assert.throws(() => {
    jouer(anne, sql`INSERT INTO t_privee (id) VALUES ('moitié')`, sql`INSERT INTO inconnue VALUES (1)`)
  })
  ecriture(
    anne,
    (base) => base.run(sql`INSERT INTO t_privee (id) VALUES ('refusée')`),
    () => 'Un refus.',
  )
  for (const id of ['moitié', 'refusée']) assert.equal(lire(anne, id), undefined)
})

test('plus de 500 lignes lues d’un coup : refus', () => {
  const suite = (n: number) =>
    sql`WITH RECURSIVE s(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM s LIMIT ${n}) SELECT n FROM s`
  assert.equal(lecture(anne).all(suite(500)).length, 500)
  assert.throws(() => lecture(anne).all(suite(501)), TropDeLignes)
})

test('deux personnes servies en même temps ne se mélangent pas', async () => {
  creer('de-bob', bob)
  const relire = async (qui: Moi) => {
    const base = lecture(qui) // gardée pendant que l'autre est servie
    for (let i = 0; i < 200; i++) {
      await Promise.resolve()
      for (const ligne of base.all<{ proprietaire: string }>(sql`SELECT proprietaire FROM t_privee`))
        assert.equal(ligne.proprietaire, qui.email)
    }
  }
  await Promise.all([relire(anne), relire(bob)])
})

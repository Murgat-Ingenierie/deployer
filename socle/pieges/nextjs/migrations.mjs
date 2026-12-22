// Migrations interdites : chacune arrête l'app au démarrage avec la raison attendue, sans rien écrire. Les permises
// passent et gardent les fiches liées. Le socle seul est essayé : base et tables sont propres à ce fichier.
// Lancé dans l'app assemblée, avec --conditions=react-server (socle-ci.yml, job « pieges-nextjs »).
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { DatabaseSync } from 'node:sqlite'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const dossier = mkdtempSync(join(tmpdir(), 'migrations-'))
process.env.DATA_DIR = dossier // lu par #socle/reglages, donc importé après
const { migrer } = await import('#socle/migrations')

const TABLES = [
  'CREATE TABLE fiche (id TEXT PRIMARY KEY, titre TEXT, proprietaire TEXT)',
  'CREATE TABLE ligne (id TEXT PRIMARY KEY, fiche TEXT REFERENCES fiche(id) ON DELETE CASCADE, proprietaire TEXT)',
  'CREATE TABLE commun (id TEXT PRIMARY KEY, nom TEXT, creePar TEXT)',
]
/** Ce qu'écrit drizzle-kit pour rendre une colonne obligatoire. */
const REFAIRE = [
  'PRAGMA foreign_keys=OFF',
  'CREATE TABLE __new_fiche (id TEXT PRIMARY KEY, titre TEXT NOT NULL, proprietaire TEXT)',
  'INSERT INTO __new_fiche(id, titre, proprietaire) SELECT id, titre, proprietaire FROM fiche',
  'DROP TABLE fiche',
  'ALTER TABLE __new_fiche RENAME TO fiche',
  'PRAGMA foreign_keys=ON',
]
const INTERDITES = [
  ['copie du privé vers le commun', /recopie des lignes/, "INSERT INTO commun SELECT id, titre, 'x' FROM fiche"],
  [
    'copie par UPDATE',
    /recopie des lignes/,
    "INSERT INTO commun VALUES ('1', 'x', 'x')",
    'UPDATE commun SET nom = (SELECT titre FROM fiche)',
  ],
  [
    'copie par une nouvelle table',
    /recopie des lignes/,
    'CREATE TABLE autre AS SELECT titre, id AS creePar FROM fiche',
  ],
  [
    'seconde instruction oubliée',
    /sépare ses instructions/,
    "INSERT INTO commun VALUES ('2', 'x', 'x'); UPDATE commun SET nom = 'y'",
  ],
  [
    'déclencheur caché',
    /not authorized/,
    "CREATE TRIGGER t AFTER INSERT ON fiche BEGIN INSERT INTO commun VALUES (new.id, new.titre, 'x'); END",
  ],
  ['autre base', /not authorized/, "ATTACH ':memory:' AS autre"],
  ['fin de la transaction', /not authorized/, 'COMMIT'],
  ['lien cassé', /lien\(s\) cassé\(s\)/, 'DELETE FROM fiche'],
]

/** Démarre l'app avec ces migrations ; rend la raison de l'arrêt, ou rien. */
function demarrer(...lots) {
  const migrations = join(dossier, 'migrations')
  rmSync(migrations, { recursive: true, force: true })
  mkdirSync(join(migrations, 'meta'), { recursive: true })
  const entries = lots.map((_, idx) => ({ idx, when: idx, tag: String(idx), breakpoints: true }))
  writeFileSync(join(migrations, 'meta/_journal.json'), JSON.stringify({ entries }))
  for (const [i, lot] of lots.entries())
    writeFileSync(join(migrations, `${i}.sql`), lot.join(';\n--> statement-breakpoint\n'))
  let raison
  console.error = ({ message, cause }) => (raison = `${message} (${cause?.message})`)
  process.exit = (code) => assert.equal(code, 1)
  migrer(() => undefined, migrations)
  return raison
}
/** Tout ce que contient la base. */
function contenu() {
  using base = new DatabaseSync(join(dossier, 'app.db'), { readOnly: true })
  const tables = base.prepare("SELECT name FROM sqlite_schema WHERE type IN ('table', 'trigger')").all()
  return tables.map(({ name }) => [name, base.prepare(`SELECT * FROM "${name}"`).all()])
}

try {
  assert.equal(demarrer(TABLES), undefined)
  {
    using base = new DatabaseSync(join(dossier, 'app.db'))
    base.exec("INSERT INTO fiche VALUES ('1', 'a', 'x'); INSERT INTO ligne VALUES ('1', '1', 'x')")
  }
  assert.equal(demarrer(TABLES, REFAIRE), undefined)
  const avant = contenu()
  assert.equal(avant.find(([table]) => table === 'ligne')[1].length, 1, 'fiches liées gardées')
  for (const [nom, raison, ...sql] of INTERDITES) {
    assert.match(demarrer(TABLES, REFAIRE, sql) ?? 'passée', raison, nom)
    assert.deepEqual(contenu(), avant, `${nom} : rien n'est écrit`)
  }
  assert.equal(demarrer(TABLES, REFAIRE, ["INSERT INTO commun VALUES ('9', 'Siège', 'socle')"]), undefined)
  console.log(`Migrations : ${INTERDITES.length} interdites sur ${INTERDITES.length} refusées, 3 permises passées.`)
} finally {
  rmSync(dossier, { recursive: true, force: true })
}

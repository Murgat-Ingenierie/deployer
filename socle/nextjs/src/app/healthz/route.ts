import { subscribe } from 'node:diagnostics_channel'
import { DatabaseSync } from 'node:sqlite'
import { connection } from 'next/server'
import { ESSAIS, FICHIER_BASE, NOM_APP } from '#socle/reglages'

// En essais, les tests imposés lisent ici combien de requêtes SQL une page a coûté.
const mesures = { requetes: 0 }
if (ESSAIS) subscribe('sqlite.db.query', () => mesures.requetes++)

export async function GET(): Promise<Response> {
  await connection()
  using base = new DatabaseSync(FICHIER_BASE, { readOnly: true })
  base.prepare('SELECT count(*) FROM _migrations').get()
  return Response.json({ etat: 'ok', app: NOM_APP, ...(ESSAIS && mesures) })
}

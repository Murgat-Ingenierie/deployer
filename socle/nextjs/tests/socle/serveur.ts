// Avant tous les tests : base neuve, données fictives des deux personnes d'essai, puis l'app construite,
// lancée comme en ligne. Les tests lui parlent en HTTP, à travers tous ses contrôles.
import { spawn, type ChildProcess } from 'node:child_process'
import { once } from 'node:events'
import { mkdtempSync, rmSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import deploy from '../../deploy.json' with { type: 'json' }

let app: ChildProcess | undefined
let dossier = ''

const portLibre = () =>
  new Promise<number>((rendre) => {
    const s = createServer().listen(0, '127.0.0.1', () => {
      const adresse = s.address()
      s.close(() => {
        rendre(typeof adresse === 'object' && adresse ? adresse.port : 0)
      })
    })
  })

export async function globalSetup(): Promise<void> {
  dossier = mkdtempSync(join(tmpdir(), 'socle-'))
  const port = await portLibre()
  Object.assign(process.env, {
    DATA_DIR: dossier,
    PORT: String(port),
    HOSTNAME: '127.0.0.1',
    SOCLE_ESSAIS: '1',
    APP_URL: `https://${deploy.nom}.exemple.invalid`,
    ADRESSE: `http://127.0.0.1:${port}`,
  })
  app = spawn(process.execPath, ['.next/standalone/server.js'], { stdio: ['ignore', 'ignore', 'inherit'] })
  try {
    await pret(port)
    await remplir()
  } catch (erreur) {
    await globalTeardown() // sinon l'app resterait en marche derrière un essai raté
    throw erreur
  }
}

async function pret(port: number): Promise<void> {
  for (let essai = 0; essai < 100; essai++) {
    if (
      await fetch(`http://127.0.0.1:${port}/healthz`).then(
        (r) => r.ok,
        () => false,
      )
    )
      return
    await new Promise((r) => setTimeout(r, 100))
  }
  throw new Error("l'app ne démarre pas")
}

async function remplir(): Promise<void> {
  const [{ generer }, { ecriture }, { moi }] = await Promise.all([
    import('../donnees.ts'),
    import('#socle/base'),
    import('./personnes.ts'),
  ])
  // Dix fiches de l'un, dix de l'autre : quel que soit le tri, une page qui montre trop montre les deux.
  for (let debut = 1; debut <= 300; debut += 10)
    for (const nom of ['essai', 'autre'])
      ecriture(moi(nom, 'admin'), (base) => {
        for (let n = debut; n < debut + 10; n++) generer(base, `${nom}-${String(n).padStart(3, '0')}`, n)
      })
}

/** Windows n'efface pas une base encore ouverte : l'app s'arrête d'abord, et ce processus ferme la sienne. */
export async function globalTeardown(): Promise<void> {
  if (app?.exitCode === null && app.kill()) await once(app, 'exit')
  const { fermer } = await import('#socle/base')
  fermer()
  rmSync(dossier, { recursive: true, force: true, maxRetries: 10 })
}

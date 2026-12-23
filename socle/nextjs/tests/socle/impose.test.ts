// Tests imposés : ils valent pour toute app, sans la connaître (routes et actions lues dans la construction).
import assert from 'node:assert/strict'
import { globSync, readFileSync } from 'node:fs'
import { DatabaseSync } from 'node:sqlite'
import { before, test } from 'node:test'
import { ACCES } from '#metier/acces'
import type { Role } from '#socle/proteger'
import { seuil } from '../../scripts/seuils.mjs'
import { anonyme, connecte, formulaires, remplir, signature } from './personnes.ts'

const lire = (nom: string): unknown => JSON.parse(readFileSync(`.next/${nom}.json`, 'utf8'))
interface Route {
  page: string
  regex: string
}
const { staticRoutes, dynamicRoutes } = lire('routes-manifest') as { staticRoutes: Route[]; dynamicRoutes: Route[] }
const routes = [...staticRoutes, ...dynamicRoutes].filter((r) => r.page !== '/healthz' && !r.page.startsWith('/_'))
interface Action {
  filename: string
  exportedName: string
  workers: Record<string, unknown>
}
const { node: actions } = lire('server/server-reference-manifest') as { node: Record<string, Action> }
const EMAIL = { 'X-Auth-Request-Email': 'essai@exemple.fr' }
/** Une liste mène à cinquante fiches semblables : huit pages par route suffisent, et chaque route est vue. */
const PAR_ROUTE = 8

const ROLES = Object.keys(ACCES.roles) as Role[]
const profils: Record<string, Role[]> = { 'sans rôle': [], ...Object.fromEntries(ROLES.map((r) => [r, [r]])) }
const ouvrent = new Set<string>(['admin', ...Object.values(ACCES.voirTout).flat()])
/** Les rôles qui ne montrent à personne les fiches d'un autre. */
const simples = ROLES.filter((r) => !ouvrent.has(r))

const routeDe = (chemin: string) => {
  const [sans = ''] = chemin.split('?')
  return (routes.find((r) => r.page === sans) ?? routes.find((r) => new RegExp(r.regex).test(sans)))?.page
}

/** Les pages qu'une personne atteint, par les liens, depuis chaque route sans paramètre. */
async function parcourir(nom: string, roles: Role[]) {
  const personne = connecte(nom, ...roles)
  const pages = new Map<string, Awaited<ReturnType<typeof anonyme>> & { requetes: number; route: string }>()
  const file = staticRoutes.filter((r) => routes.includes(r)).map((r) => r.page)
  const compter = async () => (JSON.parse((await anonyme('/healthz')).texte) as { requetes: number }).requetes
  for (const chemin of file) {
    const route = routeDe(chemin)
    if (!route || pages.has(chemin) || [...pages.values()].filter((p) => p.route === route).length >= PAR_ROUTE)
      continue
    const avant = await compter()
    const page = await personne.ouvrir(chemin)
    pages.set(chemin, { ...page, route, requetes: (await compter()) - avant })
    for (const [, lien = ''] of page.texte.matchAll(/href="(\/[^"#]*)"/g))
      if (!/^\/(_next|oauth2)/.test(lien)) file.push(lien.replaceAll('&amp;', '&'))
  }
  return pages
}

/** Pour chaque table privée ou commune : ses lignes, et les textes venus de fiches d'essai. */
function tables(colonne: 'proprietaire' | 'creePar') {
  using base = new DatabaseSync(`${process.env.DATA_DIR ?? ''}/app.db`, { readOnly: true })
  return base
    .prepare("SELECT t.name FROM sqlite_schema t, pragma_table_info(t.name) c WHERE t.type = 'table' AND c.name = ?")
    .all(colonne)
    .map(({ name }) => {
      const lignes = JSON.stringify(base.prepare(`SELECT * FROM "${String(name)}"`).all())
      return { nom: String(name), lignes, marques: marques(lignes) }
    })
}
const marques = (texte: string): string[] => texte.toLowerCase().match(/essai-[0-9a-f-]+/g) ?? []
/** Tous les textes qu'ont portés les fiches privées d'essai, même effacées depuis. */
const secrets = new Set<string>()
const retenir = () => {
  for (const { marques } of tables('proprietaire')) for (const marque of marques) secrets.add(marque)
}

/** De quoi remplir un champ ; un texte n'appartient qu'à essai. */
const deviner = (type: string) =>
  ({ number: '7', date: '2026-01-15', email: 'essai@exemple.fr', checkbox: 'on' })[type] ??
  `essai-${crypto.randomUUID()}`

before(async () => {
  // Chaque formulaire que voit essai part une fois, rempli de textes qui n'appartiennent qu'à essai.
  for (const roles of Object.values(profils)) {
    retenir()
    for (const [chemin, { texte }] of await parcourir('essai', roles))
      for (const formulaire of formulaires(texte)) {
        const { statut } = await anonyme(chemin, {
          method: 'POST',
          body: remplir(formulaire, deviner),
          headers: connecte('essai', ...roles).headers,
        })
        // 404 : un formulaire précédent a effacé la fiche.
        assert.ok(statut < 400 || statut === 404, `le formulaire de ${chemin} répond ${statut}`)
      }
  }
  retenir()
})

test('sans identité sûre, aucune route ne répond', async () => {
  const forges = [
    {},
    { ...EMAIL, Authorization: 'Bearer x' },
    { ...EMAIL, 'X-Forwarded-Email': 'a@b.fr' },
    { ...EMAIL, X_Auth_Request_Email: 'a@b.fr' },
    { 'X-Auth-Request-Email': 'a@b.fr, c@d.fr' },
  ]
  for (const { page } of [...routes, { page: '/inconnue' }])
    for (const headers of forges)
      for (const method of ['GET', 'POST', 'PUT', 'DELETE'])
        assert.equal((await anonyme(page, { method, headers })).statut, 401, `${method} ${page}`)
})

test('une action refuse un inconnu et un autre site', async () => {
  for (const id of Object.keys(actions)) {
    const envoyer = (headers: Record<string, string>) =>
      anonyme('/', { method: 'POST', body: '[]', headers: { 'Next-Action': id, ...headers } })
    assert.equal((await envoyer({ 'Sec-Fetch-Site': 'same-origin' })).statut, 401)
    assert.equal((await envoyer({ ...EMAIL, 'Sec-Fetch-Site': 'cross-site' })).statut, 403)
    assert.equal((await envoyer({ ...EMAIL, Origin: 'https://ailleurs.fr' })).statut, 403)
  }
})

test('sans le rôle demandé, ni la page ni l’action ne répondent', async () => {
  const role = (fichier: string, forme: string) =>
    new RegExp(`${forme}\\(\\s*\\{[^}]*?role: '`).test(readFileSync(fichier, 'utf8'))
  const personne = connecte('essai')
  // « app/(groupe)/fiches/[id]/page » : /fiches/x
  const adresse = (page: string) => {
    const dossiers = page.split(/[\\/]/).slice(1, -1)
    return `/${dossiers.filter((d) => !d.startsWith('(')).join('/')}`.replace(/\[[^/]+\]/g, 'x')
  }
  for (const fichier of globSync('src/app/**/page.tsx'))
    if (role(fichier, 'export default page'))
      assert.equal((await personne.ouvrir(adresse(fichier.slice('src/'.length)))).statut, 403, fichier)
  for (const [id, { filename, exportedName, workers }] of Object.entries(actions))
    if (role(filename, `export const ${exportedName} = action`)) {
      const headers = { ...personne.headers, 'Next-Action': id }
      const [page = ''] = Object.keys(workers)
      assert.equal((await anonyme(adresse(page), { method: 'POST', body: '[]', headers })).statut, 403, exportedName)
    }
})

test('un formulaire réservé à un rôle n’écrit rien pour les autres', async () => {
  const simple = connecte('essai')
  const pages = await parcourir('essai', [])
  const ouverts = new Set([...pages.values()].flatMap(({ texte }) => formulaires(texte).map(signature)))
  const contenu = () => [...tables('proprietaire'), ...tables('creePar')].map((t) => t.lignes).join()
  for (const chemin of pages.keys())
    for (const role of ROLES)
      for (const formulaire of formulaires((await connecte('essai', role).ouvrir(chemin)).texte)) {
        if (ouverts.has(signature(formulaire))) continue
        const avant = contenu()
        await anonyme(chemin, { method: 'POST', body: remplir(formulaire, deviner), headers: simple.headers })
        assert.ok(contenu() === avant, `${chemin} : son action oublie « role: '${role}' »`)
      }
})

test('chaque page se sert, vite et sans excès, pour chaque rôle', async () => {
  const vues = new Set<string>()
  for (const [profil, roles] of Object.entries(profils))
    for (const [chemin, { statut, texte, requetes, entetes, route }] of await parcourir('essai', roles)) {
      const ou = `${profil} ${chemin}`
      assert.ok(statut < 500, `${ou} répond ${statut}`)
      assert.ok(requetes <= seuil('requetes'), `${ou} : ${requetes} requêtes SQL (une par ligne ?)`)
      assert.ok(texte.length <= seuil('octets'), `${ou} : ${texte.length} octets`)
      assert.ok((texte.match(/<tr/g)?.length ?? 0) <= seuil('lignes_tableau'), `${ou} : trop de lignes, pagine`)
      assert.match(entetes.get('content-security-policy') ?? '', /script-src 'self' 'nonce-[^']{22,}'; /)
      assert.equal(entetes.get('set-cookie'), null)
      if (statut === 200) vues.add(route)
    }
  assert.deepEqual(
    routes.map((r) => r.page).filter((r) => !vues.has(r)),
    [],
    'pages que les données fictives ne font pas atteindre',
  )
})

test('aucune saisie ne fait planter un formulaire', async () => {
  const absurdes = [
    '',
    ' ',
    '-1',
    '1e999',
    '2026-02-31',
    '\u0000',
    "'; DROP TABLE x --",
    '<img src=x onerror=x>',
    'é'.repeat(100_000),
  ]
  const faits = new Set<string>()
  for (const roles of Object.values(profils))
    for (const [chemin, { texte }] of await parcourir('essai', roles))
      for (const formulaire of formulaires(texte).filter((f) => faits.size < faits.add(signature(f)).size))
        for (const absurde of absurdes) {
          const { statut, texte: rendu } = await anonyme(chemin, {
            method: 'POST',
            body: remplir(formulaire, () => absurde),
            headers: connecte('essai', ...roles).headers,
          })
          assert.ok(statut < 500, `${chemin} répond ${statut} à « ${absurde.slice(0, 20)} »`)
          assert.doesNotMatch(rendu, /<img src=x/)
        }
})

test('personne ne voit les fiches d’une autre', async () => {
  for (const { nom, lignes } of tables('proprietaire'))
    assert.notEqual(lignes, '[]', `${nom} n'a aucune fiche fictive : complète tests/donnees.ts`)
  assert.ok(secrets.size > 0 || tables('proprietaire').length === 0, 'tests/donnees.ts ne se sert pas de « marque »')
  const autre = connecte('autre', ...simples)
  const chemins = new Set(
    [await parcourir('essai', simples), await parcourir('autre', simples)].flatMap((p) => [...p.keys()]),
  )
  for (const chemin of chemins)
    assert.deepEqual(
      marques((await autre.ouvrir(chemin)).texte).filter((m) => secrets.has(m)),
      [],
      `autre voit une fiche d'essai sur ${chemin}`,
    )
})

test('aucune table commune ne recopie un texte privé', () => {
  for (const { nom, marques } of tables('creePar'))
    assert.deepEqual(
      marques.filter((m) => secrets.has(m)),
      [],
      `${nom} recopie un texte privé`,
    )
})

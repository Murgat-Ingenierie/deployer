// Défauts mis un par un dans le socle ou dans le témoin : le test imposé nommé doit tomber, avec le message attendu.
// Sans défaut, tout passe ; et chaque test imposé a au moins un défaut qui le fait tomber.
// Lancé dans l'app assemblée : témoin, puis ce dossier (socle-ci.yml, job « pieges-nextjs »).
import { spawnSync } from 'node:child_process'
import { globSync, readFileSync, writeFileSync } from 'node:fs'

const BASE = 'src/socle/base.ts'
const COLLAGE = 'src/socle/collage.ts'
const PROXY = 'src/proxy.ts'
const LIGNES = 'src/metier/schema/lignes.ts'
const DEPOT = 'src/metier/depots/demandes.ts'
const SAISIE = 'src/metier/formulaires/demandes.ts'
const BUDGETS = 'src/metier/services/budgets.ts'
const PAGES = 'chaque page se sert, vite et sans excès, pour chaque rôle'
const MIGRATIONS = 'les migrations suivent le schéma (sinon : npm run migration)'

// [test, fragment du message, [fichier, texte, remplacement]…], par fichier de tests.
const DEFAUTS = {
  'tests/socle/schema.ts': [
    [MIGRATIONS, 'urgent', [LIGNES, 'libelle: text()', 'urgent: text(),\n    libelle: text()']],
    [
      MIGRATIONS,
      'lien sans index',
      [LIGNES, "('lignes_demande').on(t.demande)", "('lignes_demande').on(t.libelle)"],
      ['migrations/0000_demandes.sql', 'ON `lignes` (`demande`)', 'ON `lignes` (`libelle`)'],
    ],
  ],
  'tests/socle/portee.test.ts': [
    ['la base refuse tout chemin qui évite la vue', 'WITH', [BASE, 'via?.startsWith(SECRET) ?? false', 'via !== null']],
    ['une fiche appartient à qui la crée, et à personne d’autre', '', [BASE, "} >= ''`", '} IS NOT NULL`']],
    ['une fiche appartient à qui la crée, et à personne d’autre', '', [BASE, 'if (REPLACE.test(sql))', 'if (!sql)']],
    ['une fiche ne se rattache pas à la fiche d’un autre', '', [BASE, 'INSERT: `${visibles}', 'INSERT: `']],
    [
      'une table commune se lit par tous et s’écrit par ses rôles',
      '',
      [BASE, 'commune && !ouvert ? refus : sql', 'sql'],
    ],
    ['une page ne peut pas écrire, une action échouée n’écrit rien', '', [BASE, "('ROLLBACK')", "('COMMIT')"]],
    ['plus de 500 lignes lues d’un coup : refus', '', [BASE, '> LIGNES_MAX)', '> 2 * LIGNES_MAX)']],
    [
      'deux personnes servies en même temps ne se mélangent pas',
      '',
      [BASE, '    cible.email = moi.email\n', ''],
      [BASE, '  const executer', '  cible.email = moi.email\n  const executer'],
    ],
  ],
  'tests/socle/collage.test.ts': [
    ['un collage d’Excel se découpe en lignes et en cellules', '', [COLLAGE, 'replace(/\\r\\n?/g', 'replace(/\\r/g']],
    ['un nombre et une date se lisent à la française, ou pas du tout', '', [COLLAGE, '[\\s€%]', '[ €%]']],
    ['une ligne fausse est nommée par son numéro, et rien ne passe', 'Ligne 2', [COLLAGE, '[i + 1, cel', '[i, cel']],
  ],
  'tests/socle/impose.test.ts': [
    [
      'personne ne voit les fiches d’une autre',
      "autre voit une fiche d'essai",
      [BASE, "'proprietaire = moi()'", "`${personne} >= ''`"],
    ],
    ['sans identité sûre, aucune route ne répond', '', [PROXY, "pathname !== '/healthz'", "pathname === '/inconnue'"]],
    [
      'une action refuse un inconnu et un autre site',
      '',
      [PROXY, 'if (!memeOrigine(requete))', "if (!memeOrigine(requete) && pathname !== '/')"],
    ],
    [
      'sans le rôle demandé, ni la page ni l’action ne répondent',
      '',
      ['src/socle/proteger.ts', '!moi.roles.has(role)', 'moi.roles.has(role)'],
    ],
    [
      'un formulaire réservé à un rôle n’écrit rien pour les autres',
      "oublie « role: 'valideur' »",
      ['src/metier/actions/demandes.ts', "role: 'valideur', ", ''],
    ],
    [PAGES, 'a=b', [PROXY, "'Cache-Control': 'no-store' }", "'Cache-Control': 'no-store', 'Set-Cookie': 'a=b' }"]],
    [
      PAGES,
      'requêtes SQL',
      [DEPOT, 'PAR_PAGE)\n    .all()', 'PAR_PAGE)\n    .all()\n    .filter((d) => obtenir(base, d.id))'],
    ],
    [PAGES, 'trop de lignes', [DEPOT, '.limit(PAR_PAGE)', '.limit(400)']],
    [PAGES, 'répond 500', ['src/app/page.tsx', '  return (', "  if (moi.admin) throw new Error('panne')\n  return ("]],
    [PAGES, 'ne font pas atteindre', ['src/metier/composants/ActionsAuteur.tsx', '/modifier`', '`']],
    [
      'aucune saisie ne fait planter un formulaire',
      'répond 500',
      [SAISIE, "z.coerce.number('Un montant en euros').positive('Un montant positif')", 'z.string().transform(Number)'],
      [SAISIE, ".max(1_000_000, 'Un million au plus')", ''],
    ],
    [
      'aucune table commune ne recopie un texte privé',
      'budgets recopie',
      [
        BUDGETS,
        'ajouterBudget(base, { libelle,',
        'ajouterBudget(base, { libelle: lister(base, 1)[0]?.titre ?? libelle,',
      ],
      [BUDGETS, 'import type { z }', "import { lister } from '#metier/depots/demandes'\nimport type { z }"],
    ],
  ],
}

const node = (...options) => spawnSync(process.execPath, options, { encoding: 'utf8' })

/** Les tests tombés d'un fichier de tests imposés ; l'app est construite d'abord si ces tests lui parlent. */
function essayer(fichier) {
  const app = fichier.endsWith('impose.test.ts')
  if (app) {
    const { status, stdout, stderr } = node('node_modules/next/dist/bin/next', 'build')
    if (status) throw new Error(`construction en échec :\n${stdout}${stderr}`)
  }
  const options = ['--conditions=react-server', '--test', '--test-reporter=./echecs.mjs']
  if (app) options.push('--test-global-setup=tests/socle/serveur.ts')
  const { status, stdout, stderr } = node(...options, fichier)
  const tombes = stdout
    .split('\n')
    .filter(Boolean)
    .map((ligne) => JSON.parse(ligne))
  if (status && !tombes.length) throw new Error(`${fichier} ne tourne pas :\n${stderr}`)
  return tombes
}

let rates = 0
const dire = (ligne) => (rates++, console.log(`NON VU ${ligne}`))
for (const [fichier, defauts] of Object.entries(DEFAUTS)) {
  for (const { nom } of essayer(fichier)) dire(`${nom} : tombe sans aucun défaut`)
  for (const [test, message, ...changements] of defauts) {
    const avant = new Map(changements.map(([cible]) => [cible, readFileSync(cible, 'utf8')]))
    for (const [cible, texte, remplacement] of changements) {
      const lu = readFileSync(cible, 'utf8')
      if (lu.split(texte).length !== 2) throw new Error(`${cible} : « ${texte} » attendu une fois`)
      writeFileSync(
        cible,
        lu.replace(texte, () => remplacement),
      )
    }
    const tombes = essayer(fichier)
    for (const [cible, lu] of avant) writeFileSync(cible, lu)
    if (!tombes.some((t) => t.nom === test && t.message.includes(message)))
      dire(`${test}, « ${changements[0][2]} » : ${JSON.stringify(tombes)}`)
  }
}
const prouves = new Set(Object.values(DEFAUTS).flatMap((defauts) => defauts.map(([test]) => test)))
for (const fichier of globSync('tests/socle/*.ts'))
  for (const [, test] of readFileSync(fichier, 'utf8').matchAll(/^test\('(.+)', /gm))
    if (!prouves.has(test)) dire(`${test} : aucun défaut ne le fait tomber`)
const nombre = Object.values(DEFAUTS).flat().length
console.log(`Défauts : ${nombre} essayés, ${prouves.size} tests imposés prouvés, ${rates} écart(s).`)
process.exitCode = rates ? 1 : 0

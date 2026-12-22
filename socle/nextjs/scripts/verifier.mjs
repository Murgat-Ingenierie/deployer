// Tous les contrôles de l'app, dans l'ordre. Le même fichier sert sur l'ordinateur (npm run verifier) et dans le
// conteneur de la plateforme, où l'app est déjà construite (--construite --rapports=<dossier>). Chaque outil est
// lancé par node, sans shell : rien ne dépend du système (Windows, macOS, Linux). La structure se vérifie par
// python3, comme dans la session de Claude ; la plateforme l'a déjà fait hors du conteneur.
import { spawnSync } from 'node:child_process'

const construite = process.argv.includes('--construite')
const rapports = process.argv.find((a) => a.startsWith('--rapports='))?.slice('--rapports='.length)
const outil = (chemin, ...options) => ['node_modules/' + chemin, ...options]
const SOCLE = ['--conditions=react-server', '--test']
const rapporter = (forme, vers = 'stdout') => [`--test-reporter=${forme}`, `--test-reporter-destination=${vers}`]
/** Des tests contre l'app construite ; pour la plateforme, aussi un rapport JUnit (outillage/junit.py). */
const essais = (rapport, ...options) => [
  ...SOCLE,
  '--disable-warning=MaxListenersExceededWarning', // trois rapporteurs à la fois : sans effet
  '--test-global-setup=tests/socle/serveur.ts',
  ...rapporter('spec'),
  ...(rapports ? rapporter('junit', `${rapports}/${rapport}.xml`) : []),
  ...options,
]
const couverts = ['services', 'depots'].map((d) => `--test-coverage-include=src/metier/${d}/**`)

function lancer(nom, options, programme = process.execPath) {
  console.log(`\n=== ${nom} ===`)
  const { status, error } = spawnSync(programme, options, { stdio: 'inherit' })
  if (error?.code === 'ENOENT') return console.log(`${programme} manque ici : la plateforme fera ce contrôle.`)
  if (status !== 0) echecs.push(nom)
  return status === 0
}

const echecs = []
if (!construite) {
  const socleCheck = ['.squelette/outils/socle_check', 'verifier', '--referentiel', '.squelette', '--app', '.']
  lancer('Session', ['-I', '-B', '-S', '.claude/hooks/_etat_session.py'], 'python3')
  lancer('Structure', ['-I', '-B', ...socleCheck], 'python3')
}
lancer('Mise en forme', outil('prettier/bin/prettier.cjs', '--check', '.'))
lancer('ESLint', outil('eslint/bin/eslint.js', '.'))
lancer('Migrations', [...SOCLE, 'tests/socle/schema.ts'])
if (construite || lancer('Types et construction', outil('next/dist/bin/next', 'build'))) {
  lancer('Tests imposés', essais('socle', 'tests/socle/*.test.ts'))
  lancer(
    'Tests de l’app',
    essais(
      'metier',
      '--test-concurrency=1', // une seule base : deux fichiers de tests ne s'y croisent pas
      '--experimental-test-coverage',
      '--test-coverage-include-all',
      ...couverts,
      ...rapporter('./tests/socle/couverture.ts'),
      'tests/{pages,services}/**/*.test.ts',
    ),
  )
}
console.log(echecs.length ? `\nEn échec : ${echecs.join(' ; ')}` : '\nTout est vert.')
process.exit(echecs.length ? 1 : 0)

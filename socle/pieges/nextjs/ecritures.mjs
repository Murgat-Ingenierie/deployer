// Écritures interdites : chacune est posée dans le témoin, et ESLint doit la refuser avec la phrase attendue. Les
// permises (sans phrase attendue) passent toutes les règles.
// Lancé dans l'app assemblée : témoin, puis ce dossier (socle-ci.yml, job « pieges-nextjs »).
import { ESLint } from 'eslint'
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname } from 'node:path'

const PAGE = "import { page } from '#socle/proteger'\n"
const suite = (nombre, forme) => Array.from({ length: nombre }, (_, i) => forme(i + 1)).join('')
const PIEGES = [
  // Pages
  ['src/app/a/page.tsx', 'export default function A() { return <p>a</p> }', 'Une page s’écrit'],
  ['src/app/b/page.tsx', `${PAGE}export const dynamic = 'force-static'\nexport default page({}, () => <p>a</p>)`, 'Une page n’exporte'],
  ['src/app/c/page.tsx', `${PAGE}export default page({}, async () => { 'use server'; return <p>a</p> })`, 'Pas de cache'],
  ['src/app/d/page.tsx', `import { headers } from 'next/headers'\n${PAGE}export default page({}, async () => <p>{(await headers()).get('a')}</p>)`, "Ici, seuls s'importent"],
  ['src/app/e/page.tsx', `import { lecture } from '#socle/base'\n${PAGE}export default page({}, ({ moi }) => <p>{String(lecture(moi))}</p>)`, "Ici, seuls s'importent"],
  ['src/app/f/page.tsx', `${PAGE}export default page({}, async () => <p>{(await fetch('https://x.fr')).status}</p>)`, 'Réservé au socle'],
  ['src/app/g/page.tsx', `${PAGE}export default page({}, () => <p>{process.env.HOME}</p>)`, 'Réservé au socle'],
  ['src/app/h/page.tsx', `${PAGE}export default page({}, () => <p><input type="password" /></p>)`, 'aucun mot de passe'],
  ['src/app/i/page.tsx', `${PAGE}export default page({}, () => <p dangerouslySetInnerHTML={{ __html: 'x' }} />)`, 'Du HTML écrit'],
  ['src/app/j/page.tsx', `${PAGE}const x = { __html: 'x' } as const\nconst p = { dangerouslySetInnerHTML: x } as const\nexport default page({}, () => <p {...p} />)`, 'Du HTML écrit'],
  // Valeurs partagées entre toutes les personnes
  ['src/metier/services/a.ts', 'let vu = 0\nexport const f = () => vu++', 'const seulement'],
  ['src/metier/services/b.ts', 'export let vu = 0\nexport const f = () => vu++', 'const seulement'],
  ['src/metier/services/c.ts', 'const vus: string[] = []\nexport const f = (x: string) => { vus.push(x) }', 'fige-la'],
  ['src/metier/services/d.ts', 'export const vus: string[] = []', 'fige-la'],
  ['src/metier/services/e.ts', 'const vus = new Map<string, string>()\nexport const f = (x: string) => vus.set(x, x)', 'crée-le dans la fonction'],
  ['src/metier/services/n.ts', 'const vus = { m: new Map<string, string>() } as const\nexport const f = (x: string) => vus.m.set(x, x)', 'crée-le dans la fonction'],
  ['src/metier/services/o.ts', "const memoire = () => {\n  let vu = ''\n  return (x: string) => (vu ||= x)\n}\nexport const f = memoire()", 'crée-le dans la fonction'],
  // Contrôles qu'on ferait taire
  ['src/metier/services/f.ts', '// eslint-disable-next-line\nlet vu = 0\nexport const f = () => vu++', 'const seulement'],
  ['src/metier/services/g.ts', '// @ts-ignore\nexport const f = (a: number): string => a', '@ts-ignore'],
  ['src/metier/services/h.ts', 'export const f = (a: unknown) => (a as { b: string }).b', 'Do not use any type assertions'],
  ['src/metier/services/i.ts', 'export const f = (a: any) => a.b', 'Unexpected any'],
  ['src/metier/services/j.ts', "export const f = (m: string) => m.endsWith('exemple.fr')", 'ne reconnaît pas les essais'],
  ['tests/services/a.test.ts', "import { test } from 'node:test'\ntest.skip('a', () => undefined)", 'ne se saute pas'],
  ['src/metier/services/p.ts', '/* node:coverage disable */\nexport const f = () => 1', 'node:coverage'],
  // Couches
  ['src/metier/app.ts', "import { DatabaseSync } from 'node:sqlite'\nexport const f = () => new DatabaseSync('/data/app.db')", "Ici, seuls s'importent"],
  ['src/metier/services/k.ts', "import { readFileSync } from 'node:fs'\nexport const f = () => readFileSync('/etc/passwd')", "Ici, seuls s'importent"],
  ['src/metier/services/l.ts', "export const f = () => import('node:fs')", 'Un import'],
  ['src/metier/services/m.ts', "import { eq } from 'drizzle-orm'\nexport const f = eq", "Ici, seuls s'importent"],
  ['src/metier/depots/a.ts', "import { sql } from 'drizzle-orm'\nexport const f = (x: string) => sql.raw(x)", 'sql.raw'],
  ['src/metier/schema/a.ts', "import { text } from 'drizzle-orm/sqlite-core'\nimport { tablePrivee } from '#socle/schema'\nexport const a = tablePrivee('a', { motDePasse: text() })", 'Aucun mot de passe'],
  ['src/metier/actions/a.ts', "'use server'\nexport async function f() { await Promise.resolve() }", 'Une action s’écrit'],
  ['src/metier/actions/b.ts', "import { action } from '#socle/proteger'\nimport { formDemande } from '#metier/formulaires/demandes'\nexport const f = action({ formulaire: formDemande }, () => ({}))", 'commence par'],
  // Composants
  ['src/metier/composants/A.tsx', "import { obtenir } from '#metier/depots/demandes'\nexport const A = () => <p>{obtenir.name}</p>", "Ici, seuls s'importent"],
  ['src/metier/composants/B.tsx', "export const B = () => <p style={{ color: 'red' }}>a</p>", 'module.css'],
  ['src/metier/composants/C.tsx', "'use client'\nexport const C = () => <p>{document.cookie}</p>", 'Réservé au socle'],
  ['src/metier/composants/D.tsx', "'use client'\nimport { useRef } from 'react'\nexport function D({ x }: { x: string }) {\n  const r = useRef<HTMLParagraphElement>(null)\n  return <p ref={r} onClick={() => { if (r.current) r.current.innerHTML = x }} />\n}", 'Du HTML écrit'],
  ['src/metier/composants/E.tsx', `export const E = () => <p>{'${'x'.repeat(2000)}'}</p>`, 'est une donnée'],
  ['src/metier/composants/a.module.css', '#x { color: red !important; }', 'Unexpected !important'],
  // Données écrites dans le code
  ['src/metier/services/q.ts', `export const BUDGETS = [${suite(6, (i) => `{ service: 'S${i}', mois: [1, 2, 3, 4, 5, ${i}] }, `)}] as const`, '42 valeurs dans le code'],
  ['src/metier/services/r.ts', `export const f = (s: string) => new Map([${suite(16, (i) => `['S${i}', ${i} * 100], `)}]).get(s)`, '32 valeurs dans le code'],
  ['src/metier/services/s.ts', `export const f = () => ({ ${suite(31, (i) => `s${i}: -${i}, `)}})`, '31 valeurs dans le code'],
  ['src/metier/services/w.ts', `export const f = () => ({ ${suite(16, (i) => `Service${i}: ${i}00, `)}})`, '32 valeurs dans le code'],
  ['src/metier/services/x.ts', `export const f = () => \`${suite(16, (i) => `S${i};${i}00;${i}50\\n`)}\`.split('\\n')`, '48 valeurs dans le code'],
  ['src/metier/services/y.ts', `export const f = (): unknown => JSON.parse('[${suite(40, (i) => `{"nom":"S${i}","budget":${i}00},`)}0]')`, '41 valeurs dans le code'],
  ['src/app/k/page.tsx', `${PAGE}export default page({}, () => <table><tbody>${suite(6, (i) => `<tr><td>S${i}</td><td><b>{${i}}</b> €</td></tr>`)}</tbody></table>)`, 'Plus de 10 cellules'],
  ['src/metier/composants/F.tsx', `export const F = () => <select>${suite(11, (i) => `<option value="${i}">S${i}</option>`)}</select>`, 'Plus de 10 cellules'],
  ['src/metier/composants/G.tsx', `export const G = () => <dl>${suite(11, (i) => `<dt>S${i}</dt><dd>${i}</dd>`)}</dl>`, 'Plus de 10 cellules'],
  ['src/metier/composants/I.tsx', `export const I = () => <ul>${suite(6, (i) => `<li>S${i} : ${i}200</li><li>S${i}<strong>${i} 200 € HT</strong></li>`)}</ul>`, 'Plus de 10 cellules'],
  ['src/metier/composants/J.tsx', `const L = ({ m }: { m: number | string }) => <li>{m}</li>\nexport const J = () => <ul>${suite(6, (i) => `<L m={-${i}00} /><L m="${i}0 %" />`)}</ul>`, 'Plus de 10 cellules'],
  ['src/metier/composants/K.tsx', `import { euros } from '#metier/services/montants'\nexport const K = () => <dl>${suite(6, (i) => `<dt>{euros(${i}00)}</dt><dd>{euros(${i}00)}</dd>`)}</dl>`, 'Plus de 10 cellules'],
  ['src/metier/composants/M.tsx', `export const M = () => <svg>${suite(11, (i) => `<rect height="${i}" /><text>${i}00</text>`)}</svg>`, 'Plus de 10 cellules'],
]
// Ce que les consignes recommandent, et ce que le contrôle tolère : un petit barème, qui irait mieux dans la base.
const PERMISES = [
  ['src/metier/acces.ts', `import { acces } from '#socle/acces'\nexport const ACCES = acces({\n  admins: [],\n  roles: { valideur: { description: 'Valide', personnes: [${suite(40, (i) => `'p${i}@temoin.test', `)}] } },\n  voirTout: { demandes: ['valideur'] },\n  ecrireCommun: {},\n})`],
  ['src/metier/services/t.ts', `export const APP = { titre: 'App', menu: [${suite(20, (i) => `{ nom: 'Page ${i}', vers: '/p${i}' }, `)}] } as const`],
  ['src/metier/services/u.ts', `export const MOIS = [${suite(12, (i) => `'mois ${i}', `)}] as const\nexport const BAREME = [${suite(6, (i) => `{ jusque: ${i}000, taux: 0.${i} }, `)}] as const`],
  ['src/metier/services/v.ts', `export const COLONNES = [${suite(12, (i) => `{ cle: 'c${i}', titre: 'Colonne ${i}', cote: 'droite', largeur: 12 }, `)}] as const`],
  ['src/metier/services/z.ts', `export const f = (x: string) => [${suite(31, (i) => `\`\${x} ${i}\`, `)}]`],
  ['src/metier/formulaires/a.ts', `import { z } from 'zod'\nexport const formA = z.object({\n${suite(20, (i) => `  c${i}: z.string().trim().min(3, 'Trois lettres au moins').max(120, '120 lettres au plus'),\n`)}  statut: z.enum(['ouverte', 'close']),\n})`],
  ['src/metier/schema/b.ts', `import { text } from 'drizzle-orm/sqlite-core'\nimport { tableCommune } from '#socle/schema'\nexport const b = tableCommune('b', {\n${suite(20, (i) => `  c${i}: text({ enum: ['a', 'b', 'c'] }).notNull().default('a'),\n`)}})`],
  ['src/metier/composants/H.tsx', `export const H = ({ x }: { x: string }) => <table><tbody>${suite(12, (i) => `<tr><th>C${i}</th><td>{x}</td><td>Le {x}</td></tr>`)}${suite(6, (i) => `<tr><td>${i} €</td></tr>`)}</tbody></table>`],
  ['src/metier/composants/N.tsx', `import { Champ } from '#ui/Formulaire'\nexport const N = () => <>${suite(12, (i) => `<Champ nom="c${i}" libelle="Colonne ${i}" type="number" min={0} max={${i}00} />`)}</>`],
  ['src/metier/composants/O.tsx', `export const O = ({ x }: { x: number }) => <ul>${suite(12, (i) => `<li>Étape ${i} : <b>{x} €</b>, 10 % au plus.</li>`)}<svg viewBox="0 0 24 24"><path d="${suite(20, (i) => `L${i},${i} `)}" /></svg></ul>`],
  ['tests/services/b.test.ts', `import { test } from 'node:test'\ntest('a', () => [${'1, '.repeat(40)}])`],
]
const ECRITURES = [...PIEGES, ...PERMISES]

const avant = new Map(ECRITURES.map(([fichier]) => [fichier, existsSync(fichier) && readFileSync(fichier)]))
for (const [fichier, code] of ECRITURES) {
  mkdirSync(dirname(fichier), { recursive: true })
  writeFileSync(fichier, `${code}\n`)
}
const rendus = await new ESLint().lintFiles(ECRITURES.map(([fichier]) => fichier))
let rates = 0
for (const [fichier, , attendu] of ECRITURES) {
  if (avant.get(fichier)) writeFileSync(fichier, avant.get(fichier))
  else rmSync(fichier.startsWith('src/app/') ? dirname(fichier) : fichier, { recursive: true })
  const messages = rendus.find((r) => r.filePath.endsWith(`/${fichier}`))?.messages.map((m) => m.message) ?? ['pas lu']
  if (attendu ? messages.some((m) => m.includes(attendu)) : !messages.length) continue
  rates++
  console.log(`ÉCART ${fichier} : ${attendu ?? 'aucun message'} attendu, obtenu : ${messages.join(' | ') || 'rien'}`)
}
console.log(`Écritures : ${PIEGES.length} interdites, ${PERMISES.length} permises, ${rates} écart(s).`)
process.exitCode = rates ? 1 : 0

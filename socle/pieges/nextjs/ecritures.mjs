// Écritures interdites : chacune est posée dans le témoin, et ESLint doit la refuser avec la phrase attendue.
// Lancé dans l'app assemblée : témoin, puis ce dossier (socle-ci.yml, job « pieges-nextjs »).
import { ESLint } from 'eslint'
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { dirname } from 'node:path'

const PAGE = "import { page } from '#socle/proteger'\n"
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
]

const avant = new Map(PIEGES.map(([fichier]) => [fichier, existsSync(fichier) && readFileSync(fichier)]))
for (const [fichier, code] of PIEGES) {
  mkdirSync(dirname(fichier), { recursive: true })
  writeFileSync(fichier, `${code}\n`)
}
const rendus = await new ESLint().lintFiles(PIEGES.map(([fichier]) => fichier))
let rates = 0
for (const [fichier, , attendu] of PIEGES) {
  if (avant.get(fichier)) writeFileSync(fichier, avant.get(fichier))
  else rmSync(fichier.startsWith('src/app/') ? dirname(fichier) : fichier, { recursive: true })
  const messages = rendus.find((r) => r.filePath.endsWith(`/${fichier}`))?.messages.map((m) => m.message) ?? []
  if (messages.some((m) => m.includes(attendu))) continue
  rates++
  console.log(`NON VU ${fichier} : « ${attendu} » attendu, obtenu : ${messages.join(' | ') || 'rien'}`)
}
console.log(`Écritures interdites : ${PIEGES.length - rates} sur ${PIEGES.length} refusées.`)
process.exitCode = rates ? 1 : 0

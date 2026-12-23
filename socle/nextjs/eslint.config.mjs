// Règles du code de l'app. noInlineConfig : aucun commentaire ne peut en faire taire une.
import css from '@eslint/css'
import next from '@next/eslint-plugin-next'
import hooks from 'eslint-plugin-react-hooks'
import ts from 'typescript-eslint'
import { donnees } from './scripts/donnees.mjs'
import { seuil } from './scripts/seuils.mjs'

const refus = (selector, message) => ({ selector, message })
const seulement = (couche, ...admis) => ({
  files: [`src/${couche}`],
  rules: {
    'no-restricted-imports': [
      'error',
      {
        patterns: [
          {
            regex: `^(?!(?:${admis.join('|')})$)`,
            message: `Ici, seuls s'importent : ${admis.join(', ')}. Le reste va dans sa couche (CLAUDE.md, « Où va chaque chose »).`,
          },
        ],
      },
    ],
  },
})

const PARTOUT = [
  refus(
    'JSXAttribute[name.name="dangerouslySetInnerHTML"], Property[key.name="dangerouslySetInnerHTML"], MemberExpression[property.name=/^(inner|outer|insertAdjacent)HTML$/]',
    'Du HTML écrit à la main ouvre une faille : écris des éléments.',
  ),
  refus(
    'JSXOpeningElement[name.name=/^(script|iframe|object|embed|style|link|base|meta|html|head|body)$/]',
    'Cet élément appartient au socle.',
  ),
  refus('JSXAttribute[name.name="style"]', 'Un style va dans le .module.css du composant.'),
  refus(
    'JSXAttribute[name.name="type"][value.value="password"]',
    'La plateforme connecte les personnes : aucun mot de passe dans l’app.',
  ),
  refus(
    'ExpressionStatement[directive=/^use (cache|server)/]',
    'Pas de cache partagé entre personnes ; « use server » seulement en tête de src/metier/actions.',
  ),
  refus('ImportExpression, MetaProperty, TSImportEqualsDeclaration', 'Un import s’écrit en tête de fichier.'),
  refus(
    'VariableDeclaration[kind!="const"]:not(:function *)',
    'Une variable de module est partagée entre toutes les personnes : const seulement.',
  ),
  refus(
    ':matches(VariableDeclarator, VariableDeclarator > TSSatisfiesExpression) > :matches(ArrayExpression, ObjectExpression):not(:function *)',
    'Une valeur de module est partagée entre toutes les personnes : fige-la avec « as const ».',
  ),
  refus(
    [
      'NewExpression:not([callee.object.name="Intl"])',
      'PropertyDefinition[static=true]',
      'AssignmentExpression',
      'CallExpression[callee.type=/Function/]',
      ':matches(VariableDeclarator, TSAsExpression *) > CallExpression[callee.name]:not([callee.name=/^(action|acces|tablePrivee|tableCommune|createContext)$/])',
    ]
      .map((forme) => `${forme}:not(:function *)`)
      .join(', '),
    'Ce qui se crée au chargement du module est partagé entre toutes les personnes : crée-le dans la fonction qui s’en sert.',
  ),
  refus(
    ':matches(Literal[value=/^[^]{2000}/], TemplateElement[value.raw=/^[^]{2000}/])',
    'Un texte aussi long est une donnée : elle va dans la base, pas dans le code.',
  ),
  refus(
    'MemberExpression[object.name="sql"][property.name="raw"]',
    'sql.raw colle du texte dans la requête : passe la valeur par sql`…${valeur}…`.',
  ),
  refus(
    ':matches(Literal[value=/\\.invalid|exemple\\.fr|x-essai|x-auth-request|x-forwarded/i], TemplateElement[value.raw=/\\.invalid|exemple\\.fr|x-essai|x-auth-request|x-forwarded/i])',
    "Le code ne lit pas l'identité lui-même et ne reconnaît pas les essais : { moi } vient de page() et action().",
  ),
]
const GLOBALES = [
  'fetch',
  'process',
  'globalThis',
  'window',
  'self',
  'document',
  'eval',
  'Function',
  'XMLHttpRequest',
  'WebSocket',
  'EventSource',
  'localStorage',
  'sessionStorage',
  'indexedDB',
  'navigator',
  'require',
  'setInterval',
]

export default ts.config(
  { ignores: ['.next/', 'migrations/', 'next-env.d.ts', '.squelette/', '.donnees/'] },
  { linterOptions: { noInlineConfig: true } },
  {
    files: ['**/*.{ts,tsx}'],
    extends: [ts.configs.strictTypeChecked],
    languageOptions: { parserOptions: { projectService: true } },
    plugins: { '@next/next': next, 'react-hooks': hooks },
    rules: {
      ...next.configs['core-web-vitals'].rules,
      ...hooks.configs.recommended.rules,
      '@typescript-eslint/restrict-template-expressions': ['error', { allowNumber: true }],
      '@typescript-eslint/no-floating-promises': [
        'error',
        { allowForKnownSafeCalls: [{ from: 'package', package: 'node:test', name: ['test'] }] },
      ],
    },
  },
  {
    files: ['src/metier/**/*.{ts,tsx}', 'src/app/**/page.tsx', 'tests/{pages,services}/**', 'tests/donnees.ts'],
    rules: {
      '@typescript-eslint/ban-ts-comment': ['error', { 'ts-expect-error': true }],
      '@typescript-eslint/consistent-type-assertions': ['error', { assertionStyle: 'never' }],
      'no-restricted-globals': [
        'error',
        ...GLOBALES.map((name) => ({
          name,
          message: 'Réservé au socle : une app simple ne sort pas de la plateforme et ne lit pas son environnement.',
        })),
      ],
      'no-restricted-syntax': ['error', ...PARTOUT],
      'no-warning-comments': ['error', { terms: ['node:coverage'], location: 'anywhere' }],
      'max-lines': ['error', { max: seuil('fichier'), skipBlankLines: true, skipComments: true }],
      'max-lines-per-function': ['error', { max: seuil('fonction'), skipBlankLines: true, skipComments: true }],
      complexity: ['error', seuil('complexite')],
      'max-depth': ['error', seuil('imbrication')],
      'max-params': ['error', seuil('parametres')],
    },
  },
  {
    files: ['src/metier/**/*.{ts,tsx}', 'src/app/**/page.tsx'],
    plugins: { app: { rules: { donnees } } },
    rules: { 'app/donnees': 'error' },
  },
  {
    files: ['src/app/**/page.tsx'],
    rules: {
      'no-restricted-syntax': [
        'error',
        ...PARTOUT,
        refus(
          'ExportDefaultDeclaration > :not(CallExpression[callee.name="page"])',
          'Une page s’écrit : export default page({ role: … }, ({ moi, base }) => …).',
        ),
        refus('ExportNamedDeclaration, ExportAllDeclaration', 'Une page n’exporte que sa page.'),
      ],
    },
  },
  {
    files: ['src/metier/actions/*.ts'],
    rules: {
      'no-restricted-syntax': [
        'error',
        ...PARTOUT.filter((r) => !r.selector.includes('use (cache')),
        refus(
          'Program:not(:has(> ExpressionStatement:first-child[directive="use server"]))',
          'Ce fichier commence par « use server ».',
        ),
        refus(
          'ExportNamedDeclaration > VariableDeclaration > VariableDeclarator > :not(CallExpression[callee.name="action"]).init, ExportNamedDeclaration > :not(VariableDeclaration), ExportNamedDeclaration[specifiers.length>0], ExportDefaultDeclaration, ExportAllDeclaration',
          'Une action s’écrit : export const nom = action({ role: …, formulaire }, (donnees, { base }) => …).',
        ),
      ],
    },
  },
  {
    files: ['src/metier/schema/*.ts'],
    rules: {
      'no-restricted-syntax': [
        'error',
        ...PARTOUT,
        refus(
          'Property[key.name=/^(password|motDePasse|mdp|token|secret|hash)$/i]',
          'Aucun mot de passe ni jeton dans une app.',
        ),
      ],
    },
  },
  {
    files: ['tests/{pages,services}/**'],
    rules: {
      'no-restricted-syntax': [
        'error',
        refus(
          ':matches(MemberExpression[property.name=/^(skip|only|todo|mock)$/], Property[key.name=/^(skip|only|todo)$/])',
          'Un test ne se saute pas et ne remplace pas le socle.',
        ),
      ],
      'max-lines-per-function': 'off',
    },
  },
  seulement(
    'app/**/page.tsx',
    'react',
    '#metier/(app|actions/.+|services/.+|depots/.+)',
    '#composants/.+',
    '#ui/.+',
    '#socle/proteger',
  ),
  seulement('metier/{app,acces}.ts', '#socle/acces'),
  seulement('metier/actions/*.ts', '#metier/(formulaires|services)/.+', '#socle/proteger'),
  seulement(
    'metier/services/*.ts',
    'zod',
    '#metier/(depots|services|formulaires|schema)/.+',
    '#socle/(proteger|collage)',
  ),
  seulement('metier/depots/*.ts', 'drizzle-orm', '#metier/(depots|schema)/.+', '#socle/proteger'),
  seulement('metier/schema/*.ts', 'drizzle-orm', 'drizzle-orm/sqlite-core', '#metier/schema/.+', '#socle/schema'),
  seulement('metier/formulaires/*.ts', 'zod', '#metier/schema/.+', '#socle/collage'),
  seulement(
    'metier/composants/*.tsx',
    'react',
    '#metier/(app|actions/.+|services/.+|schema/.+)',
    '#composants/.+',
    '#ui/.+',
    '\\./[A-Za-z]+\\.module\\.css',
  ),
  {
    files: ['src/metier/**/*.css'],
    plugins: { css },
    language: 'css/css',
    extends: [css.configs.recommended],
    rules: {
      'css/selector-complexity': ['error', { maxIds: 0, maxCombinators: 2, maxUniversals: 0 }],
      'css/use-baseline': 'off',
      'css/no-invalid-properties': ['error', { allowUnknownVariables: true }],
      'max-lines': ['error', seuil('css')],
    },
  },
)

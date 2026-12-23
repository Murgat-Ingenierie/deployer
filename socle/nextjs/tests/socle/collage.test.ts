// Des lignes copiées d'Excel : des tabulations, des fins de ligne Windows, des nombres et des dates à la française.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { z } from 'zod'
import { chaqueLigne, collage, date, nombre } from '#socle/collage'

const champ = collage(
  z.object({
    nom: z.string().trim().min(2, 'Un nom'),
    montant: z.preprocess(nombre, z.number('Un montant')),
    jour: z.preprocess(date, z.iso.date('Une date jj/mm/aaaa').optional()),
  }),
)
const refus = (texte: string) => champ.safeParse(texte).error?.issues[0]?.message

test('un collage d’Excel se découpe en lignes et en cellules', () => {
  const lues = champ.parse(
    'Siège\t1 234,50 €\t31/01/2026\r\n\t\t\r\n"Atelier\r\n""nord"""\t-3\t\r\nTube 6"\t0,5\t1/2/2026\r\n',
  )
  assert.deepEqual(
    [...lues],
    [
      [1, { nom: 'Siège', montant: 1234.5, jour: '2026-01-31' }],
      [3, { nom: 'Atelier\n"nord"', montant: -3, jour: undefined }],
      [4, { nom: 'Tube 6"', montant: 0.5, jour: '2026-02-01' }],
    ],
  )
  assert.equal(refus('Siège\t9\t\n"\t8\t\n"\t7\t\n'), 'Ligne 2 : Un nom (colonne 1)\nLigne 3 : Un nom (colonne 1)')
})

test('un nombre et une date se lisent à la française, ou pas du tout', () => {
  assert.deepEqual(['1\u202f234,50\u00a0€', '20 %', '-1200', ' -   € ', '1.5', ''].map(nombre), [
    1234.5,
    20,
    -1200,
    0,
    1.5,
    undefined,
  ])
  for (const faux of ['1.234,50', '1,234.50', '1.200 €', '12\n15', 'douze', '#N/A', '1/2'])
    assert.ok(Number.isNaN(nombre(faux)), faux)
  const lue = (cellule: string) => z.preprocess(date, z.iso.date()).safeParse(cellule).data
  assert.deepEqual(['31/01/2026', '1/2/2026', '2026-01-31'].map(lue), ['2026-01-31', '2026-02-01', '2026-01-31'])
  for (const fausse of ['31/02/2026', '31/01/26', '01/31/2026', '31/01', 'hier', ''])
    assert.equal(lue(fausse), undefined, fausse)
})

test('une ligne fausse est nommée par son numéro, et rien ne passe', () => {
  assert.equal(
    refus('Siège\t10\t\n\nAtelier\tdix\t31/02/2026\nDépôt\t10\n'),
    'Ligne 3 : Un montant (colonne 2), Une date jj/mm/aaaa (colonne 3)\nLigne 4 : 2 colonne(s) au lieu de 3',
  )
  const periode = z.object({ debut: z.string(), fin: z.string() }).refine((p) => p.debut < p.fin, 'Fin avant le début')
  assert.equal(collage(periode).safeParse('b\ta').error?.issues[0]?.message, 'Ligne 1 : Fin avant le début')
  assert.equal(refus(' \r\n'), 'Colle au moins une ligne')
  assert.equal(refus('Siège\t10\t\n'.repeat(2000)), undefined)
  assert.match(refus('Siège\t10\t\n'.repeat(2001)) ?? '', /^2001 lignes, 2000 au plus/)
  const lignes = new Map(Array.from({ length: 12 }, (_, i) => [i + 1, i]))
  assert.match(chaqueLigne(lignes, () => 'En double.') ?? '', /Ligne 10 : En double.\nEt 2 autre\(s\) ligne\(s\)/)
  assert.equal(
    chaqueLigne(lignes, () => undefined),
    undefined,
  )
})

import assert from 'node:assert/strict'
import { test } from 'node:test'
import { compter, lister, obtenir } from '#metier/depots/demandes'
import { cloreDemande, creerDemande } from '#metier/services/demandes'
import { euros } from '#metier/services/montants'
import { ecriture, lecture } from '#socle/base'
import { moi } from '../socle/personnes.ts'

const paul = moi('paul')
const nouvelle = () => ecriture(paul, (base) => creerDemande(base, { titre: 'Un écran', montant: 210.5 }))

test('le montant est gardé en centimes', () => {
  const centimes = obtenir(lecture(paul), nouvelle())?.montantCentimes ?? 0
  assert.equal(centimes, 21050)
  assert.equal(euros(centimes), '210,50\u00a0€')
})

test('la liste ne compte que les demandes de la personne', () => {
  const lea = moi('lea')
  ecriture(lea, (base) => creerDemande(base, { titre: 'Une chaise', montant: 10 }))
  assert.deepEqual(
    lister(lecture(lea), 1).map((d) => d.titre),
    ['Une chaise'],
  )
  assert.equal(compter(lecture(lea)), 1)
})

test('une demande ne se clôt qu’une fois', () => {
  const id = nouvelle()
  const clore = (qui: typeof paul) => ecriture(qui, (base) => cloreDemande(base, id))
  assert.match(clore(moi('jean')) ?? '', /n’existe pas/)
  assert.equal(clore(paul), undefined)
  assert.match(clore(paul) ?? '', /déjà close/)
})

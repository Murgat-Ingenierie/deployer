import assert from 'node:assert/strict'
import { test } from 'node:test'
import { compter, lignesDe, lister, obtenir } from '#metier/depots/demandes'
import { creerDemande, decider, detailler, lireStatut, modifierDemande, supprimer } from '#metier/services/demandes'
import { ecriture, lecture } from '#socle/base'
import { moi } from '../socle/personnes.ts'

const paul = moi('paul')
const chef = moi('chef', 'valideur')
const nouvelle = (qui = paul) => ecriture(qui, (base) => creerDemande(base, { titre: 'Un écran', budget: null }))
const ajouter = (qui: typeof paul, demande: string, montant: number) =>
  ecriture(qui, (base) => detailler(base, qui, { demande, libelle: 'Écran', montant }))

test('le total d’une demande est la somme de ses lignes, en centimes', () => {
  const lea = moi('lea')
  const id = nouvelle(lea)
  ajouter(lea, id, 210.5)
  ajouter(lea, id, 0.1)
  assert.deepEqual(
    lister(lecture(lea), 1).map((d) => Number(d.total)),
    [21060],
  )
  assert.equal(compter(lecture(lea), 'attente'), 1)
  assert.equal(compter(lecture(lea), 'validee'), 0)
})

test('seul son auteur change une demande, et seulement tant qu’elle attend', () => {
  const id = nouvelle()
  const changer = (qui: typeof paul) =>
    ecriture(qui, (base) => modifierDemande(base, qui, { id, titre: 'Deux écrans', budget: null }))
  assert.match(changer(chef) ?? '', /pas à toi/)
  assert.match(ajouter(moi('jean'), id, 10) ?? '', /pas à toi/)
  assert.equal(changer(paul), undefined)
  assert.equal(obtenir(lecture(paul), id)?.titre, 'Deux écrans')
  const trancher = () => ecriture(chef, (base) => decider(base, { id, decision: 'refusee' }))
  assert.equal(trancher(), undefined)
  assert.match(trancher() ?? '', /plus à décider/)
  assert.match(changer(paul) ?? '', /déjà décidée/)
  assert.match(ecriture(paul, (base) => supprimer(base, paul, id)) ?? '', /déjà décidée/)
})

test('effacer une demande efface ses lignes', () => {
  const id = nouvelle()
  ajouter(paul, id, 10)
  assert.equal(lignesDe(lecture(paul), id).length, 1)
  assert.equal(
    ecriture(paul, (base) => supprimer(base, paul, id)),
    undefined,
  )
  assert.equal(obtenir(lecture(paul), id), undefined)
  assert.equal(lignesDe(lecture(paul), id).length, 0)
})

test('un statut inconnu dans l’adresse montre toutes les demandes', () => {
  assert.equal(lireStatut('refusee'), 'refusee')
  assert.equal(lireStatut('x'), undefined)
})

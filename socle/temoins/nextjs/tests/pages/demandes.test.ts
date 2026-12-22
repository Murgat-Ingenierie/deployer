import assert from 'node:assert/strict'
import { test } from 'node:test'
import { connecte } from '../socle/personnes.ts'

const marie = connecte('marie')
const creer = async (titre: string) => (await marie.envoyer('/demandes/nouvelle', { titre })).url

test('une demande se crée, se détaille et se décide', async () => {
  const url = await creer('Une perceuse')
  await marie.envoyer(url, { libelle: 'Perceuse', montant: '129.90' })
  assert.match((await marie.ouvrir(url)).texte, /En attente[\s\S]*Perceuse[\s\S]*129,90/)
  const chef = connecte('chef', 'valideur')
  assert.match((await chef.envoyer(url, {})).texte, /Validée/)
  assert.doesNotMatch((await marie.ouvrir(url)).texte, /<form/)
  assert.match((await marie.ouvrir('/')).texte, /Une perceuse[\s\S]*129,90[\s\S]*Validée/)
  assert.doesNotMatch((await marie.ouvrir('/?statut=attente')).texte, /Une perceuse/)
})

test('une demande se modifie, par son auteur seulement', async () => {
  const url = await creer('Un écran')
  const titre = 'Deux écrans'
  assert.equal((await marie.envoyer(`${url}/modifier`, { titre })).statut, 303)
  assert.match((await marie.ouvrir(url)).texte, /<h1>Deux écrans/)
  assert.equal((await connecte('jean').ouvrir(`${url}/modifier`)).statut, 404)
  assert.match((await connecte('chef', 'valideur').envoyer(`${url}/modifier`, { titre })).texte, /pas à toi/)
})

test('une saisie refusée garde ce qui était écrit', async () => {
  const { statut, texte } = await marie.envoyer('/demandes/nouvelle', { titre: 'ab' })
  assert.equal(statut, 200)
  assert.match(texte, /Trois lettres au moins/)
  assert.match(texte, /value="ab"/)
})

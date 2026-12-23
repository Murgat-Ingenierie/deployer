import assert from 'node:assert/strict'
import { test } from 'node:test'
import { connecte } from '../socle/personnes.ts'

test('une demande se crée, se voit et se clôt', async () => {
  const marie = connecte('marie')
  const { statut, url } = await marie.envoyer('/demandes/nouvelle', { titre: 'Une perceuse', montant: '129.90' })
  assert.equal(statut, 303)
  assert.match((await marie.ouvrir(url)).texte, /Une perceuse[\s\S]*129,90/)
  assert.equal((await connecte('jean').ouvrir(url)).statut, 404)
  assert.match((await marie.envoyer(url, {})).texte, /Cette demande est close/)
  assert.match((await marie.ouvrir('/')).texte, /Une perceuse[\s\S]*Close/)
})

test('une saisie refusée garde ce qui était écrit', async () => {
  const { statut, texte } = await connecte('marie').envoyer('/demandes/nouvelle', { titre: 'ab', montant: '-3' })
  assert.equal(statut, 200)
  assert.match(texte, /Trois lettres au moins/)
  assert.match(texte, /value="ab"/)
})

import assert from 'node:assert/strict'
import { test } from 'node:test'
import { connecte } from '../socle/personnes.ts'

test('un acheteur crée un budget, que tout le monde voit', async () => {
  const saisie = { libelle: 'Outillage', plafond: '2500' }
  const acheteur = connecte('achats', 'acheteur')
  assert.equal((await acheteur.envoyer('/budgets/nouveau', saisie)).url, '/budgets')
  assert.match((await acheteur.envoyer('/budgets/nouveau', saisie)).texte, /porte déjà ce nom/)
  assert.match((await connecte('marie').ouvrir('/budgets')).texte, /Outillage[\s\S]*500,00/)
  assert.equal((await connecte('marie').ouvrir('/budgets/nouveau')).statut, 403)
})

test('la synthèse compte les demandes de tous, pour la compta seule', async () => {
  assert.match((await connecte('compta', 'compta').ouvrir('/synthese')).texte, /Budget 1[\s\S]*ligne/)
  assert.equal((await connecte('chef', 'valideur').ouvrir('/synthese')).statut, 403)
})

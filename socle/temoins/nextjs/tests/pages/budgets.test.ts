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

test('un acheteur colle ses lignes d’Excel : toutes ajoutées, ou aucune', async () => {
  const acheteur = connecte('achats', 'acheteur')
  const coller = (lignes: string) => acheteur.envoyer('/budgets/import', { lignes })
  const budgets = async () => (await acheteur.ouvrir('/budgets')).texte

  const lignes = 'Véhicules\t12\u202f500,50 €\r\n"Outils\r\nd’atelier"\t900\r\n'
  assert.match((await coller(`${lignes}Vélos\tcher\r\n`)).texte, /Ligne 3 : Un montant en euros \(colonne 2\)/)
  assert.match((await coller(`${lignes}Véhicules\t10\r\n`)).texte, /Ligne 3 : Un budget porte déjà ce nom/)
  assert.doesNotMatch(await budgets(), /Véhicules/)
  assert.equal((await coller(lignes)).url, '/budgets')
  assert.match(await budgets(), /Outils[\s\S]*900,00[\s\S]*Véhicules[\s\S]*500,50/)
  assert.equal((await connecte('marie').ouvrir('/budgets/import')).statut, 403)
})

test('la synthèse compte les demandes de tous, pour la compta seule', async () => {
  assert.match((await connecte('compta', 'compta').ouvrir('/synthese')).texte, /Budget 1[\s\S]*ligne/)
  assert.equal((await connecte('chef', 'valideur').ouvrir('/synthese')).statut, 403)
})

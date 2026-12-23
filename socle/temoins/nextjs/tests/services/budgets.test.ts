import assert from 'node:assert/strict'
import { test } from 'node:test'
import { depenses, listerBudgets } from '#metier/depots/budgets'
import { creerBudget } from '#metier/services/budgets'
import { creerDemande, detailler } from '#metier/services/demandes'
import { euros } from '#metier/services/montants'
import { ecriture, lecture } from '#socle/base'
import { moi } from '../socle/personnes.ts'

test('un budget compte les dépenses que la personne voit', () => {
  const achats = moi('achats', 'acheteur')
  const creer = () => ecriture(achats, (base) => creerBudget(base, { libelle: 'Atelier', plafond: 900 }))
  assert.equal(creer(), undefined)
  assert.match(creer() ?? '', /porte déjà ce nom/)
  const budget = listerBudgets(lecture(achats)).find((b) => b.libelle === 'Atelier')
  assert.equal(euros(budget?.plafondCentimes ?? 0), '900,00\u00a0€')

  const zoe = moi('zoe')
  ecriture(zoe, (base) => {
    const demande = creerDemande(base, { titre: 'Un établi', budget: budget?.id ?? null })
    detailler(base, zoe, { demande, libelle: 'Établi', montant: 300 })
  })
  const vu = (qui: typeof zoe) => Number(depenses(lecture(qui)).find((d) => d.id === budget?.id)?.total)
  assert.equal(vu(zoe), 30_000)
  assert.equal(vu(achats), 0)
  assert.equal(vu(moi('compta', 'compta')), 30_000)
})

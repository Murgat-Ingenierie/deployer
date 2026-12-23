import { asc, count, eq, sum } from 'drizzle-orm'
import { budgets, type Budget } from '#metier/schema/budgets'
import { demandes } from '#metier/schema/demandes'
import { lignes } from '#metier/schema/lignes'
import type { Base } from '#socle/proteger'

/** Les cent premiers, par libellé. */
export function listerBudgets(base: Base): Budget[] {
  return base.select().from(budgets).orderBy(asc(budgets.libelle)).limit(100).all()
}

export function budgetNomme(base: Base, libelle: string): Budget | undefined {
  return base.select().from(budgets).where(eq(budgets.libelle, libelle)).get()
}

export function ajouterBudget(base: Base, valeurs: Pick<Budget, 'libelle' | 'plafondCentimes'>): void {
  base.insert(budgets).values(valeurs).run()
}

/** Nombre de lignes et dépense de chaque budget, sur les demandes que la personne voit. */
export function depenses(base: Base) {
  return base
    .select({ id: budgets.id, libelle: budgets.libelle, nombre: count(lignes.id), total: sum(lignes.montantCentimes) })
    .from(budgets)
    .leftJoin(demandes, eq(demandes.budget, budgets.id))
    .leftJoin(lignes, eq(lignes.demande, demandes.id))
    .groupBy(budgets.id)
    .orderBy(asc(budgets.libelle))
    .limit(100)
    .all()
}

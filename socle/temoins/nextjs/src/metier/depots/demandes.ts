import { count, desc, eq, sum } from 'drizzle-orm'
import { demandes, type Demande, type Statut } from '#metier/schema/demandes'
import { lignes, type Ligne } from '#metier/schema/lignes'
import type { Base } from '#socle/proteger'

export const PAR_PAGE = 50

const parStatut = (statut?: Statut) => (statut ? eq(demandes.statut, statut) : undefined)

export function lister(base: Base, numero: number, statut?: Statut) {
  return base
    .select({ id: demandes.id, titre: demandes.titre, statut: demandes.statut, total: sum(lignes.montantCentimes) })
    .from(demandes)
    .leftJoin(lignes, eq(lignes.demande, demandes.id))
    .where(parStatut(statut))
    .groupBy(demandes.id)
    .orderBy(desc(demandes.creeLe))
    .limit(PAR_PAGE)
    .offset((numero - 1) * PAR_PAGE)
    .all()
}

export function compter(base: Base, statut?: Statut): number {
  return base.select({ nombre: count() }).from(demandes).where(parStatut(statut)).get()?.nombre ?? 0
}

export function obtenir(base: Base, id: string): Demande | undefined {
  return base.select().from(demandes).where(eq(demandes.id, id)).get()
}

export function ajouter(base: Base, valeurs: Pick<Demande, 'titre' | 'budget'>): string {
  const id = crypto.randomUUID()
  base
    .insert(demandes)
    .values({ id, ...valeurs })
    .run()
  return id
}

export function modifier(base: Base, id: string, valeurs: Partial<Pick<Demande, 'titre' | 'budget' | 'statut'>>): void {
  base.update(demandes).set(valeurs).where(eq(demandes.id, id)).run()
}

export function effacer(base: Base, id: string): void {
  base.delete(demandes).where(eq(demandes.id, id)).run()
}

/** Les deux cents premières lignes d'une demande. */
export function lignesDe(base: Base, demande: string): Ligne[] {
  return base.select().from(lignes).where(eq(lignes.demande, demande)).orderBy(lignes.creeLe).limit(200).all()
}

export function ajouterLigne(base: Base, valeurs: Pick<Ligne, 'demande' | 'libelle' | 'montantCentimes'>): void {
  base.insert(lignes).values(valeurs).run()
}

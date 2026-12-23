import { count, desc, eq } from 'drizzle-orm'
import { demandes, type Demande } from '#metier/schema/demandes'
import type { Base } from '#socle/proteger'

export const PAR_PAGE = 50

export function lister(base: Base, numero: number): Demande[] {
  return base
    .select()
    .from(demandes)
    .orderBy(desc(demandes.creeLe))
    .limit(PAR_PAGE)
    .offset((numero - 1) * PAR_PAGE)
    .all()
}

export function compter(base: Base): number {
  return base.select({ nombre: count() }).from(demandes).get()?.nombre ?? 0
}

export function obtenir(base: Base, id: string): Demande | undefined {
  return base.select().from(demandes).where(eq(demandes.id, id)).get()
}

export function ajouter(base: Base, valeurs: Pick<Demande, 'titre' | 'montantCentimes'>): string {
  const id = crypto.randomUUID()
  base
    .insert(demandes)
    .values({ id, ...valeurs })
    .run()
  return id
}

export function marquerClose(base: Base, id: string): void {
  base.update(demandes).set({ close: true }).where(eq(demandes.id, id)).run()
}

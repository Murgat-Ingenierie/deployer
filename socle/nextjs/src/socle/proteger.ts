import 'server-only'
import { revalidatePath } from 'next/cache'
import { headers } from 'next/headers'
import { forbidden, notFound, redirect, unauthorized } from 'next/navigation'
import type { ReactNode } from 'react'
import { z } from 'zod'
import { ecriture, Interdit, lecture, type Base } from '#socle/base'
import type { Etat } from '#socle/etat'
import { lireIdentite, type Moi, type Role } from '#socle/identite'

export type { Base, Moi, Role }

async function exiger(role?: Role): Promise<Moi> {
  const moi = lireIdentite(await headers())
  if (!moi) unauthorized()
  if (role && !moi.roles.has(role)) forbidden()
  return moi
}

export async function qui(): Promise<Moi> {
  return exiger()
}

interface Demande {
  params: Promise<Record<string, string>>
  searchParams: Promise<Record<string, string | string[] | undefined>>
}
interface Page {
  moi: Moi
  base: Base
  params: Record<string, string>
  recherche: URLSearchParams
  /** Page demandée d'une liste (?page=2), 1 par défaut : voir #ui/Pagination. */
  numero: number
}

/** Forme de toute page : `export default page({ role: '…' }, ({ moi, base }) => …)`. La base est en lecture seule. */
export function page(droits: { role?: Role }, rendre: (contexte: Page) => ReactNode) {
  return async function PageProtegee({ params, searchParams }: Demande): Promise<ReactNode> {
    const moi = await exiger(droits.role)
    const recherche = new URLSearchParams(
      Object.entries(await searchParams).flatMap(([k, v]) => (typeof v === 'string' ? [[k, v]] : [])),
    )
    const numero = Math.trunc(Math.min(Math.max(Number(recherche.get('page')) || 1, 1), 1_000_000))
    return rendre({ moi, base: lecture(moi), params: await params, recherche, numero })
  }
}

/** La fiche, ou la page 404 : une fiche d'autrui n'existe pas pour cette personne. */
export function trouver<T>(fiche: T | undefined): T {
  return fiche ?? notFound()
}

interface Retour {
  vers?: `/${string}`
  refus?: string
}
/** Annule ce que l'action a déjà écrit. */
class Refus extends Error {}

/** Forme de toute action : saisie vérifiée, rôle vérifié, une transaction qu'un refus annule. `faire` est synchrone. */
export function action<S extends z.ZodRawShape>(
  { role, formulaire }: { role?: Role; formulaire: z.ZodObject<S> },
  faire: (donnees: z.output<z.ZodObject<S>>, contexte: { moi: Moi; base: Base }) => Retour,
) {
  return async (_avant: Etat, envoi: FormData): Promise<Etat> => {
    const moi = await exiger(role)
    const saisie = Object.fromEntries(
      [...envoi].flatMap(([k, v]) => (typeof v === 'string' && !k.startsWith('$ACTION_') ? [[k, v]] : [])),
    )
    const lu = formulaire.strict().safeParse(saisie)
    if (!lu.success) {
      const { fieldErrors, formErrors } = z.flattenError(lu.error)
      return { saisie, erreurs: fieldErrors as Record<string, string[]>, message: formErrors.join(' ; ') }
    }
    let retour: Retour
    try {
      retour = ecriture(moi, (base) => {
        const rendu = faire(lu.data, { moi, base })
        if (rendu.refus) throw new Refus(rendu.refus)
        return rendu
      })
    } catch (erreur) {
      if (erreur instanceof Refus) return { saisie, message: erreur.message }
      if (!(erreur instanceof Interdit)) throw erreur
      console.error(erreur.message)
      forbidden()
    }
    revalidatePath('/', 'layout')
    if (retour.vers) redirect(retour.vers)
    return {}
  }
}

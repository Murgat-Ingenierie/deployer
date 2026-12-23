/** Forme des droits de l'app (src/metier/acces.ts) : qui a quel rôle, et ce qu'un rôle ouvre. */
type Adresse = `${string}@${string}.${string}`

export interface Acces<R extends string> {
  /** Admins de l'app : tous les rôles. */
  readonly admins: readonly Adresse[]
  readonly roles: Readonly<Record<R, { readonly description: string; readonly personnes: readonly Adresse[] }>>
  /** Table privée → rôles qui voient et modifient les fiches de tous. Sinon : chacun les siennes. */
  readonly voirTout: Readonly<Record<string, readonly R[]>>
  /** Table commune → rôles qui l'écrivent. Sinon : les admins. */
  readonly ecrireCommun: Readonly<Record<string, readonly R[]>>
}

const EMAIL = /^[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$/

/** Les droits, vérifiés au démarrage. « admin » y devient un rôle comme les autres : `page({ role: 'admin' }, …)`. */
export function acces<const R extends string>(droits: Acces<R>): Acces<R | 'admin'> {
  const admin = { description: "Administre l'app", personnes: droits.admins }
  const roles: Acces<R | 'admin'>['roles'] = { ...droits.roles, admin }
  for (const { personnes } of Object.values<typeof admin>(roles))
    for (const email of personnes)
      if (!estEmail(email)) throw new Error(`acces.ts : « ${email} » n'est pas une adresse en minuscules`)
  return Object.freeze({ ...droits, roles: Object.freeze(roles) })
}

export const estEmail = (texte: string): boolean => texte.length <= 254 && EMAIL.test(texte)

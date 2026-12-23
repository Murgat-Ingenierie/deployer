import 'server-only'
import { ACCES } from '#metier/acces'
import { estEmail } from '#socle/acces'
import { ESSAIS, ROLE_ADMIN } from '#socle/reglages'

export type Role = keyof typeof ACCES.roles
export interface Moi {
  readonly email: string
  readonly admin: boolean
  readonly roles: ReadonlySet<Role>
}

const ROLES = Object.keys(ACCES.roles) as Role[]
const INTERDITS = ['x-forwarded-email', 'x-forwarded-user', 'remote-user', 'authorization']

/** Identité posée par la plateforme (oauth2-proxy). Tout doute : null, donc 401. */
export function lireIdentite(entetes: Headers): Moi | null {
  for (const nom of entetes.keys()) if (INTERDITS.includes(nom) || nom.includes('_')) return null
  // Deux en-têtes du même nom arrivent en « a, b » : ce n'est plus une adresse.
  const email = (entetes.get('x-auth-request-email') ?? '').trim().toLowerCase()
  if (!estEmail(email)) return null
  const groupes = (entetes.get('x-auth-request-groups') ?? '').split(',').map((g) => g.trim())
  const essai = ESSAIS ? entetes.get('x-essai-roles')?.split(',') : undefined
  const a = (role: Role) => (essai ? essai.includes(role) : ACCES.roles[role].personnes.some((p) => p === email))
  const admin = groupes.includes(`role:${ROLE_ADMIN}`) || a('admin')
  return Object.freeze({ email, admin, roles: new Set(ROLES.filter((r) => admin || a(r))) })
}

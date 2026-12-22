import { NextResponse, type NextRequest } from 'next/server'
import { lireIdentite } from '#socle/identite'
import { ORIGINE } from '#socle/reglages'

const DEV = process.env.NODE_ENV === 'development'

const page = (titre: string, texte: string) =>
  `<!doctype html><html lang="fr"><meta charset="utf-8"><title>${titre}</title><h1>${titre}</h1><p>${texte}</p></html>`

/** Une écriture vient de l'app elle-même : un autre site ne peut rien faire faire à une personne connectée. */
function memeOrigine(requete: NextRequest): boolean {
  if (requete.method === 'GET' || requete.method === 'HEAD') return true
  const site = requete.headers.get('sec-fetch-site')
  return site === null ? requete.headers.get('origin') === ORIGINE : site === 'same-origin'
}

/** Premier filet, sur toute requête : identité, origine, CSP. Pages, actions et base revérifient chacune. */
export function proxy(requete: NextRequest): NextResponse {
  const { pathname } = requete.nextUrl
  if (pathname.startsWith('/_next/static/')) return NextResponse.next()
  const nonce = Buffer.from(crypto.getRandomValues(new Uint8Array(16))).toString('base64')
  const csp = `default-src 'none'; script-src 'self' 'nonce-${nonce}'${DEV ? " 'unsafe-eval'" : ''}; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'`
  const headers = new Headers(requete.headers)
  if (DEV) headers.set('x-auth-request-email', process.env.ESSAI_EMAIL ?? 'essai@exemple.fr')
  headers.set('Content-Security-Policy', csp) // Next y lit le nonce et le pose sur ses scripts
  const pose = { 'Content-Security-Policy': csp, 'Cache-Control': 'no-store' }
  const refus = (status: number, titre: string, texte: string) =>
    new NextResponse(page(titre, texte), { status, headers: { ...pose, 'Content-Type': 'text/html; charset=utf-8' } })

  if (pathname !== '/healthz' && !lireIdentite(headers))
    return refus(401, 'Connexion nécessaire', "Ouvre l'app depuis son adresse : la connexion passe par la plateforme.")
  if (!memeOrigine(requete)) return refus(403, 'Action refusée', "Cette action ne vient pas de l'app.")
  return NextResponse.next({ request: { headers }, headers: pose })
}

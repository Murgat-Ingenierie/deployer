import { ACCES } from '#metier/acces'
import type { Moi, Role } from '#socle/proteger'

const TOUS = Object.keys(ACCES.roles) as Role[]

/** La personne telle que le socle la voit : pour les tests de services et les données fictives. */
export const moi = (nom: string, ...roles: Role[]): Moi => {
  const admin = roles.includes('admin')
  return { email: `${nom}@exemple.fr`, admin, roles: new Set(TOUS.filter((r) => admin || roles.includes(r))) }
}

export interface Reponse {
  statut: number
  texte: string
  url: string
  entetes: Headers
}

async function demander(chemin: string, options: RequestInit): Promise<Reponse> {
  const r = await fetch(`${process.env.ADRESSE ?? ''}${chemin}`, { redirect: 'manual', ...options })
  return { statut: r.status, texte: await r.text(), url: r.headers.get('location') ?? chemin, entetes: r.headers }
}

export const anonyme = (chemin: string, options: RequestInit = {}) => demander(chemin, options)

/** Une personne connectée, dans son navigateur : elle ouvre des pages et envoie leurs formulaires. */
export function connecte(nom: string, ...roles: Role[]) {
  const headers = {
    'Sec-Fetch-Site': 'same-origin',
    Origin: process.env.ADRESSE ?? '',
    'X-Auth-Request-Email': `${nom}@exemple.fr`,
    'X-Essai-Roles': roles.join(),
  }
  const ouvrir = (chemin: string) => demander(chemin, { headers })
  return {
    headers,
    ouvrir,
    /** Remplit et envoie le premier formulaire de la page, comme un navigateur sans JavaScript. */
    async envoyer(chemin: string, champs: Record<string, string>): Promise<Reponse> {
      const [formulaire = ''] = formulaires((await ouvrir(chemin)).texte)
      return demander(chemin, { method: 'POST', body: remplir(formulaire, () => '', champs), headers })
    },
  }
}

/** L'action d'un formulaire et le nom de ses champs : pareils d'une ligne à l'autre d'une liste. */
export const signature = (formulaire: string): string =>
  [/&quot;id&quot;:&quot;(\w+)/, / name="(?!\$ACTION)([^"]*)"/g].flatMap((r) => formulaire.match(r) ?? []).join()

/** Les formulaires d'une page, un seul par signature. */
export function formulaires(html: string): string[] {
  const vus = new Set<string>()
  return (html.match(/<form[\s\S]*?<\/form>/g) ?? []).filter((f) => vus.size < vus.add(signature(f)).size)
}

/** Les champs d'un formulaire HTML : valeurs déjà posées, puis `champs`, puis ce que rend `deviner`. */
export function remplir(
  formulaire: string,
  deviner: (type: string) => string,
  champs: Record<string, string> = {},
): FormData {
  const envoi = new FormData()
  for (const [champ] of formulaire.matchAll(/<(?:input|textarea)[^>]*>|<select[\s\S]*?<\/select>/g)) {
    const nom = attribut(champ, 'name')
    if (!nom) continue
    const choix = [...champ.matchAll(/(<option[^>]*>)([^<]*)/g)]
      .map(([, balise = '', texte = '']) => attribut(balise, 'value') ?? texte)
      .find(Boolean)
    envoi.append(nom, champs[nom] ?? choix ?? attribut(champ, 'value') ?? deviner(attribut(champ, 'type') ?? 'text'))
  }
  return envoi
}

const attribut = (balise: string, nom: string) =>
  new RegExp(` ${nom}="([^"]*)"`).exec(balise)?.[1]?.replaceAll('&quot;', '"').replaceAll('&amp;', '&')

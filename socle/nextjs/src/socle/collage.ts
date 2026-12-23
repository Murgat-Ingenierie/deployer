import { z } from 'zod'

// Un tableau repris d'Excel : la personne copie ses lignes et les colle dans un <Champ balise="textarea">.

const LIGNES_MAX = 2000
const REFUS_MONTRES = 10
/** Une cellule et ce qui la ferme. Excel entoure de guillemets, doublés dedans, une cellule de plusieurs lignes ; un
 *  guillemet seul (« idem ») n'ouvre rien : la tabulation qui suit l'arrête. */
const CELLULE = /(?:"((?:[^"\t]|"")*)"|([^\t\n]*))([\t\n]|$)/g

function decouper(texte: string): string[][] {
  const lignes: string[][] = [[]]
  for (const [, citee, nue = '', fin] of texte.replace(/\r\n?/g, '\n').matchAll(CELLULE)) {
    lignes.at(-1)?.push(citee?.replaceAll('""', '"') ?? nue)
    if (!fin) break
    if (fin === '\n') lignes.push([])
  }
  return lignes
}

/** Donne chaque ligne au service. Rend les lignes refusées, avec leur numéro et leur raison, ou rien. */
export function chaqueLigne<T>(
  lignes: ReadonlyMap<number, T>,
  faire: (ligne: T, numero: number) => string | undefined,
): string | undefined {
  const refus = [...lignes].flatMap(([numero, ligne]) => {
    const raison = faire(ligne, numero)
    return raison ? [`Ligne ${numero} : ${raison}`] : []
  })
  const reste = refus.length - REFUS_MONTRES
  if (reste > 0) refus.splice(REFUS_MONTRES, reste, `Et ${reste} autre(s) ligne(s) à corriger.`)
  return refus.join('\n') || undefined
}

/** Champ de lignes collées, sans leurs titres : les colonnes sont les champs de `fiche`, dans l'ordre. Rend chaque
 *  fiche par son numéro de ligne ; une ligne fausse, et rien ne passe. */
export function collage<S extends z.ZodRawShape>(fiche: z.ZodObject<S>) {
  const colonnes = Object.keys(fiche.shape)
  return z.string().transform((texte, contexte) => {
    const lignes = new Map(
      decouper(texte).flatMap((cellules, i) => (cellules.some((c) => c.trim()) ? [[i + 1, cellules]] : [])),
    )
    const lues = new Map<number, z.output<z.ZodObject<S>>>()
    const lire = (cellules: string[], numero: number) => {
      if (cellules.length !== colonnes.length) return `${cellules.length} colonne(s) au lieu de ${colonnes.length}`
      const { data, error } = fiche.safeParse(Object.fromEntries(colonnes.map((nom, i) => [nom, cellules[i]])))
      if (data) lues.set(numero, data)
      return error?.issues
        .map(({ path: [nom], message }) =>
          nom === undefined ? message : `${message} (colonne ${colonnes.indexOf(String(nom)) + 1})`,
        )
        .join(', ')
    }
    const refus =
      lignes.size === 0
        ? 'Colle au moins une ligne'
        : lignes.size > LIGNES_MAX
          ? `${lignes.size} lignes, ${LIGNES_MAX} au plus à la fois : colle-les en plusieurs fois`
          : chaqueLigne(lignes, lire)
    if (refus) contexte.addIssue(refus)
    return lues
  })
}

/** « 1 234,50 € » donne 1234.5 et « 20 % » donne 20, à vérifier par z.number ; une cellule vide, rien. Refusés plutôt
 *  que mal lus : « 1.200 » (mille deux cents ?) et deux nombres dans une cellule. */
export function nombre(cellule: string): number | undefined {
  if (/\n|\d\.\d{3}(?!\d)/.test(cellule.trim())) return NaN
  const texte = cellule.replace(/[\s€%]/g, '')
  if (!texte) return undefined
  return texte === '-' ? 0 : Number(texte.replace(',', '.')) // « - € » : zéro au format Comptabilité
}

/** « 31/01/2026 » donne 2026-01-31, à vérifier par z.iso.date ; une cellule vide, rien. */
export function date(cellule: string): string | undefined {
  const [jour = '', mois = '', annee] = cellule.trim().split('/')
  return annee ? `${annee}-${mois.padStart(2, '0')}-${jour.padStart(2, '0')}` : jour || undefined
}

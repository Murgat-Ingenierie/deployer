/** Ce qu'une action rend à son formulaire : la saisie est gardée quand elle est refusée. */
export interface Etat {
  readonly saisie?: Readonly<Record<string, string>>
  readonly erreurs?: Readonly<Record<string, readonly string[]>>
  readonly message?: string
}

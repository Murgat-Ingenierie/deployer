'use client'
import { createContext, use, useActionState, useId, type ComponentProps, type ReactNode } from 'react'
import type { Etat } from '#socle/etat'

const Contexte = createContext<Etat>({})

interface Proprietes {
  action: (avant: Etat, envoi: FormData) => Promise<Etat>
  children: ReactNode
  bouton?: string
}

/** Formulaire d'une action : erreurs sous les champs, saisie gardée, double envoi impossible. */
export function Formulaire({ action, children, bouton = 'Enregistrer' }: Proprietes) {
  const [etat, envoyer, enCours] = useActionState(action, {})
  return (
    <Contexte value={etat}>
      <form action={envoyer}>
        {children}
        {etat.message && <p role="alert">{etat.message}</p>}
        <button disabled={enCours}>{enCours ? 'Envoi…' : bouton}</button>
      </form>
    </Contexte>
  )
}

/** Au-delà, le serveur couperait l'envoi (bodySizeLimit, next.config.ts) : le navigateur le dit avant. */
const LONGUEUR_MAX = 1_000_000

interface ProprietesChamp extends ComponentProps<'input'> {
  nom: string
  libelle: string
  /** « select », avec ses <option> à l'intérieur, ou « textarea ». */
  balise?: 'input' | 'select' | 'textarea'
}

/** Un champ et son libellé. `defaultValue` : la valeur actuelle de la fiche, quand on la modifie. */
export function Champ({ nom, libelle, balise = 'input', defaultValue, ...reste }: ProprietesChamp) {
  const { saisie, erreurs } = use(Contexte)
  const id = useId()
  const fautes = erreurs?.[nom]
  const Balise = balise as 'input' // les trois prennent les mêmes attributs
  const valeur = saisie?.[nom] ?? defaultValue
  return (
    <p>
      <label htmlFor={id}>{libelle}</label>
      <Balise
        key={String(valeur)} // sans cela, React vide un « select » refusé
        id={id}
        name={nom}
        defaultValue={valeur}
        aria-invalid={!!fautes}
        aria-describedby={`${id}-e`}
        onChange={({ target }) => {
          target.setCustomValidity(
            target.value.length > LONGUEUR_MAX ? 'Texte trop long : envoie-le en plusieurs fois' : '',
          )
        }}
        {...reste}
      />
      <span id={`${id}-e`} role="alert">
        {fautes?.join(' ; ')}
      </span>
    </p>
  )
}

import { trancher } from '#metier/actions/demandes'
import { Formulaire } from '#ui/Formulaire'

const CHOIX = [
  { decision: 'validee', bouton: 'Valider' },
  { decision: 'refusee', bouton: 'Refuser' },
] as const

export function Decision({ demande }: { demande: string }) {
  return CHOIX.map(({ decision, bouton }) => (
    <Formulaire key={decision} action={trancher} bouton={bouton}>
      <input type="hidden" name="id" value={demande} />
      <input type="hidden" name="decision" value={decision} />
    </Formulaire>
  ))
}

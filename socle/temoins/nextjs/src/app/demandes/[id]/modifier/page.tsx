import { ChampsDemande } from '#composants/ChampsDemande'
import { corriger } from '#metier/actions/demandes'
import { listerBudgets } from '#metier/depots/budgets'
import { obtenir } from '#metier/depots/demandes'
import { page, trouver } from '#socle/proteger'
import { Formulaire } from '#ui/Formulaire'

export default page({}, ({ base, params }) => {
  const demande = trouver(obtenir(base, params.id ?? ''))
  return (
    <>
      <h1>Modifier « {demande.titre} »</h1>
      <Formulaire action={corriger}>
        <input type="hidden" name="id" value={demande.id} />
        <ChampsDemande budgets={listerBudgets(base)} demande={demande} />
      </Formulaire>
    </>
  )
})

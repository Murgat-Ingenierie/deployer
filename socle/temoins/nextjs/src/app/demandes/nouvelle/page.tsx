import { ChampsDemande } from '#composants/ChampsDemande'
import { creer } from '#metier/actions/demandes'
import { listerBudgets } from '#metier/depots/budgets'
import { page } from '#socle/proteger'
import { Formulaire } from '#ui/Formulaire'

export default page({}, ({ base }) => (
  <>
    <h1>Nouvelle demande</h1>
    <Formulaire action={creer}>
      <ChampsDemande budgets={listerBudgets(base)} />
    </Formulaire>
  </>
))

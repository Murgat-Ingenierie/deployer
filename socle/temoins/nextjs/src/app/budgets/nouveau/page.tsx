import { creer } from '#metier/actions/budgets'
import { page } from '#socle/proteger'
import { Champ, Formulaire } from '#ui/Formulaire'

export default page({ role: 'acheteur' }, () => (
  <>
    <h1>Nouveau budget</h1>
    <Formulaire action={creer}>
      <Champ nom="libelle" libelle="Libellé" required />
      <Champ nom="plafond" libelle="Plafond (euros)" type="number" step="0.01" required />
    </Formulaire>
  </>
))

import { creer } from '#metier/actions/demandes'
import { page } from '#socle/proteger'
import { Champ, Formulaire } from '#ui/Formulaire'

export default page({}, () => (
  <>
    <h1>Nouvelle demande</h1>
    <Formulaire action={creer}>
      <Champ nom="titre" libelle="Titre" required />
      <Champ nom="montant" libelle="Montant (euros)" type="number" step="0.01" required />
    </Formulaire>
  </>
))

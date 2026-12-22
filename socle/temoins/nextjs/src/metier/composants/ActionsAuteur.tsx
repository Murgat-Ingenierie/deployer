import { ajouterLigne, retirer } from '#metier/actions/demandes'
import { Lien } from '#ui/Lien'
import { Champ, Formulaire } from '#ui/Formulaire'

/** Ce que peut faire l'auteur d'une demande tant qu'elle attend. */
export function ActionsAuteur({ demande }: { demande: string }) {
  return (
    <>
      <h2>Ajouter une ligne</h2>
      <Formulaire action={ajouterLigne} bouton="Ajouter">
        <input type="hidden" name="demande" value={demande} />
        <Champ nom="libelle" libelle="Libellé" required />
        <Champ nom="montant" libelle="Montant (euros)" type="number" step="0.01" required />
      </Formulaire>
      <Lien vers={`/demandes/${demande}/modifier`}>Modifier la demande</Lien>
      <Formulaire action={retirer} bouton="Supprimer la demande">
        <input type="hidden" name="id" value={demande} />
      </Formulaire>
    </>
  )
}

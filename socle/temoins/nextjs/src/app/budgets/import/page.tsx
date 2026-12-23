import { importer } from '#metier/actions/budgets'
import { page } from '#socle/proteger'
import { Champ, Formulaire } from '#ui/Formulaire'

export default page({ role: 'acheteur' }, () => (
  <>
    <h1>Reprendre des budgets d’Excel</h1>
    <p>
      Dans Excel, sélectionne tes lignes sans leurs titres, copie-les et colle-les ici. Deux colonnes, dans cet ordre :
      le libellé, puis le plafond en euros. Si une ligne est fausse, aucune n’est ajoutée.
    </p>
    <Formulaire action={importer} bouton="Ajouter ces budgets">
      <Champ nom="lignes" libelle="Lignes copiées d’Excel" balise="textarea" required />
    </Formulaire>
  </>
))

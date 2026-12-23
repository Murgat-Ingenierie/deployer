import { clore } from '#metier/actions/demandes'
import { obtenir } from '#metier/depots/demandes'
import { euros } from '#metier/services/montants'
import { page, trouver } from '#socle/proteger'
import { Formulaire } from '#ui/Formulaire'

export default page({}, ({ base, params }) => {
  const demande = trouver(obtenir(base, params.id ?? ''))
  return (
    <>
      <h1>{demande.titre}</h1>
      <p>
        {euros(demande.montantCentimes)}, demandés par {demande.proprietaire}
      </p>
      {demande.close ? (
        <p>Cette demande est close.</p>
      ) : (
        <Formulaire action={clore} bouton="Clore">
          <input type="hidden" name="id" value={demande.id} />
        </Formulaire>
      )}
    </>
  )
})

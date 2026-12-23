import { ActionsAuteur } from '#composants/ActionsAuteur'
import { Decision } from '#composants/Decision'
import { lignesDe, obtenir } from '#metier/depots/demandes'
import { NOMS } from '#metier/services/demandes'
import { euros } from '#metier/services/montants'
import { page, trouver } from '#socle/proteger'

export default page({}, ({ moi, base, params }) => {
  const demande = trouver(obtenir(base, params.id ?? ''))
  const attend = demande.statut === 'attente'
  return (
    <>
      <h1>{demande.titre}</h1>
      <p>
        {NOMS[demande.statut]}, demande de {demande.proprietaire}
      </p>
      <ul>
        {lignesDe(base, demande.id).map((l) => (
          <li key={l.id}>
            {l.libelle} : {euros(l.montantCentimes)}
          </li>
        ))}
      </ul>
      {attend && moi.roles.has('valideur') && <Decision demande={demande.id} />}
      {attend && demande.proprietaire === moi.email && <ActionsAuteur demande={demande.id} />}
    </>
  )
})

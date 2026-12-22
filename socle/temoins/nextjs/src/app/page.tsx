import { ListeDemandes } from '#composants/ListeDemandes'
import { compter, lister, PAR_PAGE } from '#metier/depots/demandes'
import { lireStatut, NOMS } from '#metier/services/demandes'
import { page } from '#socle/proteger'
import { Lien } from '#ui/Lien'
import { Pagination } from '#ui/Pagination'

export default page({}, ({ moi, base, recherche, numero }) => {
  const statut = lireStatut(recherche.get('statut'))
  return (
    <>
      <h1>Demandes</h1>
      <p>
        <Lien vers="/">Toutes</Lien> · <Lien vers="/?statut=attente">{NOMS.attente}</Lien>
        {moi.roles.has('compta') && (
          <>
            {' '}
            · <Lien vers="/synthese">Synthèse</Lien>
          </>
        )}
      </p>
      <ListeDemandes demandes={lister(base, numero, statut)} />
      <Pagination vers="/" numero={numero} parPage={PAR_PAGE} total={compter(base, statut)} recherche={recherche} />
    </>
  )
})

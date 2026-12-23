import { ListeDemandes } from '#composants/ListeDemandes'
import { compter, lister, PAR_PAGE } from '#metier/depots/demandes'
import { page } from '#socle/proteger'
import { Pagination } from '#ui/Pagination'

export default page({}, ({ base, numero }) => (
  <>
    <h1>Demandes</h1>
    <ListeDemandes demandes={lister(base, numero)} />
    <Pagination vers="/" numero={numero} parPage={PAR_PAGE} total={compter(base)} />
  </>
))

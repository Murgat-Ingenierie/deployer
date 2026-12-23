// Au démarrage, avant la première requête : la base est amenée à la dernière version, ou l'app s'arrête.
export async function register(): Promise<void> {
  if (process.env.NEXT_RUNTIME !== 'nodejs') return
  const [{ migrer }, { lireTables }] = await Promise.all([import('#socle/migrations'), import('#socle/base')])
  migrer(lireTables) // une table sans tablePrivee ni tableCommune arrête aussi l'app
}

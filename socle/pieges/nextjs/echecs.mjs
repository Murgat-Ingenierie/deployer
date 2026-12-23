/** Rapporteur de node:test pour defauts.mjs : une ligne JSON par test tombé de lui-même, avec son message. */
export default async function* echecs(evenements) {
  for await (const { type, data } of evenements) {
    const erreur = data.details?.error
    if (type !== 'test:fail' || erreur?.failureType !== 'testCodeFailure') continue
    yield `${JSON.stringify({ nom: data.name, message: erreur.cause?.message ?? '' })}\n`
  }
}

import { relative } from 'node:path'
import type { TestEvent } from 'node:test/reporters'
import { seuil } from '../../scripts/seuils.mjs'

/** Rapporteur de node:test : la couverture se juge par fichier, un fichier bien testé n'en rachète pas un autre. */
export default async function* couverture(evenements: AsyncIterable<TestEvent>): AsyncGenerator<string> {
  for await (const { type, data } of evenements) {
    if (type !== 'test:coverage') continue
    for (const { path, coveredLinePercent, coveredBranchPercent } of data.summary.files) {
      if (coveredLinePercent >= seuil('lignes') && coveredBranchPercent >= seuil('branches')) continue
      process.exitCode = 1
      yield `Trop peu testé : ${relative('.', path)} (${coveredLinePercent.toFixed()} % des lignes, ${coveredBranchPercent.toFixed()} % des branches)\n`
    }
  }
}

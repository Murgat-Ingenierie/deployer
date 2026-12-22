import { readFileSync } from 'node:fs'

const SEUILS = readFileSync(new URL('../.squelette/seuils.toml', import.meta.url), 'utf8')

/** Une limite de .squelette/seuils.toml : elle ne s'écrit que là. @param {string} nom @returns {number} */
export function seuil(nom) {
  const valeur = new RegExp(`^${nom} = (\\d+)`, 'm').exec(SEUILS)?.[1]
  if (!valeur) throw new Error(`.squelette/seuils.toml : « ${nom} » manque`)
  return Number(valeur)
}

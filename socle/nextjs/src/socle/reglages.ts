import 'server-only'
import deploy from '../../deploy.json' with { type: 'json' }

// Seul lecteur de l'environnement. Une incohérence arrête l'app : mieux vaut arrêtée que mal branchée.
const url = new URL(process.env.APP_URL ?? `http://${deploy.nom}.localhost:3000`)
const local = url.hostname.endsWith('.localhost')
if (url.protocol !== 'https:' && !local) throw new Error('APP_URL doit être en https')
if (url.hostname.split('.')[0] !== deploy.nom) throw new Error(`APP_URL ne correspond pas à « ${deploy.nom} »`)

export const NOM_APP = deploy.nom
export const ORIGINE = url.origin
export const ROLE_ADMIN = process.env.ROLE_ADMIN ?? 'admin-apps'
// Sur l'ordinateur (npm run essayer), la base est dans un dossier que git ignore.
const DOSSIER = process.env.DATA_DIR ?? (process.env.NODE_ENV === 'development' ? '.donnees' : '/data')
export const FICHIER_BASE = `${DOSSIER}/${deploy.base.replace('sqlite:', '')}`
/** Essais automatiques seulement : la plateforme ne donne jamais une adresse en .invalid. */
export const ESSAIS = process.env.SOCLE_ESSAIS === '1' && url.hostname.endsWith('.invalid')

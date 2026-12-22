import './socle.css'
import type { ReactNode } from 'react'
import { APP } from '#metier/app'
import { qui } from '#socle/proteger'
import { Lien } from '#ui/Lien'

export const metadata = { title: APP.titre }
const MENU: readonly { nom: string; vers: `/${string}` }[] = APP.menu

export default async function Cadre({ children }: { children: ReactNode }) {
  const moi = await qui()
  return (
    <html lang="fr">
      <body>
        <nav>
          {MENU.map(({ nom, vers }) => (
            <Lien key={vers} vers={vers}>
              {nom}
            </Lien>
          ))}
        </nav>
        <main>{children}</main>
        <footer>
          {moi.email} · <a href="/oauth2/sign_out">Se déconnecter</a>
        </footer>
      </body>
    </html>
  )
}

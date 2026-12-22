'use client'

export default function Erreur() {
  return (
    <div role="alert">
      <h1>L’app n’a pas pu répondre</h1>
      <p>Ta session a peut-être expiré. Recharge la page ; si cela continue, préviens la personne qui gère l’app.</p>
      <a href="">Recharger</a>
    </div>
  )
}

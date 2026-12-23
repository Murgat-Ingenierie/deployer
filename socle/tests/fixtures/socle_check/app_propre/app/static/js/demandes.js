// Rafraîchit la liste toutes les deux minutes (htmx écoute l'événement « rafraichir »).
document.addEventListener("DOMContentLoaded", () => {
  const liste = document.querySelector(".tableau");
  if (liste) {
    setInterval(() => liste.dispatchEvent(new Event("rafraichir")), 120000);
  }
});

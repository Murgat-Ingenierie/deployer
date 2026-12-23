// Comportements communs du socle. Seule dépendance : htmx. Aucun code en ligne (CSP).
(function () {
  "use strict";

  var MESSAGES = {
    401: "Ta session a expiré : la page va se recharger.",
    403: "Cette action t'est refusée.",
    404: "Cet élément n'existe plus.",
    422: "Certains champs sont à corriger.",
    500: "Une erreur est survenue. Réessaie dans un instant."
  };

  function montrer(texte) {
    var bandeau = document.getElementById("socle-bandeau");
    if (!bandeau) {
      return;
    }
    bandeau.textContent = texte;
    bandeau.hidden = false;
    window.setTimeout(function () {
      bandeau.hidden = true;
    }, 8000);
  }

  document.body.addEventListener("htmx:responseError", function (evenement) {
    var statut = evenement.detail.xhr.status;
    montrer(MESSAGES[statut] || MESSAGES[500]);
    if (statut === 401) {
      window.setTimeout(function () {
        window.location.reload();
      }, 1500);
    }
  });

  document.body.addEventListener("htmx:sendError", function () {
    montrer("Connexion perdue : la page va se recharger.");
    window.setTimeout(function () {
      window.location.reload();
    }, 3000);
  });
})();

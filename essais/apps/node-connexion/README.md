# Suivi des demandes

Liste des demandes de l'équipe. Connexion par Keycloak ; la page /admin est réservée au rôle « responsable ».

Configuration : créer dans Keycloak un client confidentiel `suivi-demandes` (Standard flow, redirection `APP_URL/callback`), puis renseigner `KEYCLOAK_URL`, `KEYCLOAK_REALM`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` et `APP_URL`.

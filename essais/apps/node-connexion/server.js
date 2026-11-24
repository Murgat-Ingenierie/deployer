// Suivi des demandes : connexion Keycloak (OIDC) codée dans l'app, rôle « responsable » pour /admin.
import http from 'node:http';
import crypto from 'node:crypto';

const PORT = 3000;
const KEYCLOAK_URL = process.env.KEYCLOAK_URL || 'https://sso.exemple.fr';
const REALM = process.env.KEYCLOAK_REALM || 'entreprise';
const CLIENT_ID = process.env.OIDC_CLIENT_ID || 'suivi-demandes';
const CLIENT_SECRET = process.env.OIDC_CLIENT_SECRET || '';
const APP_URL = process.env.APP_URL || `http://localhost:${PORT}`;
const issuer = `${KEYCLOAK_URL}/realms/${REALM}`;
const sessions = new Map();
const demandes = [{ id: 1, titre: 'Nouvel écran', auteur: 'alice@exemple.fr' }];

const cookie = (req, nom) => (req.headers.cookie || '').split(';').map(c => c.trim().split('='))
  .find(([n]) => n === nom)?.[1];
const charge = jeton => JSON.parse(Buffer.from(jeton.split('.')[1], 'base64url').toString());
const echapper = t => String(t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

http.createServer(async (req, res) => {
  const url = new URL(req.url, APP_URL);
  const session = sessions.get(cookie(req, 'sid'));

  if (url.pathname === '/login') {
    const params = new URLSearchParams({ client_id: CLIENT_ID, redirect_uri: `${APP_URL}/callback`, response_type: 'code', scope: 'openid email' });
    res.writeHead(302, { Location: `${issuer}/protocol/openid-connect/auth?${params}` });
    return res.end();
  }
  if (url.pathname === '/callback') {
    const r = await fetch(`${issuer}/protocol/openid-connect/token`, {
      method: 'POST',
      body: new URLSearchParams({ grant_type: 'authorization_code', code: url.searchParams.get('code') || '',
        redirect_uri: `${APP_URL}/callback`, client_id: CLIENT_ID, client_secret: CLIENT_SECRET }),
    });
    const jetons = await r.json();
    const sid = crypto.randomUUID();
    sessions.set(sid, { email: charge(jetons.id_token).email, roles: charge(jetons.access_token).realm_access?.roles || [], idToken: jetons.id_token });
    res.writeHead(302, { Location: '/', 'Set-Cookie': `sid=${sid}; HttpOnly; Path=/` });
    return res.end();
  }
  if (url.pathname === '/logout') {
    sessions.delete(cookie(req, 'sid'));
    res.writeHead(302, { 'Set-Cookie': 'sid=; Max-Age=0; Path=/',
      Location: `${issuer}/protocol/openid-connect/logout?id_token_hint=${session?.idToken || ''}&post_logout_redirect_uri=${encodeURIComponent(APP_URL)}` });
    return res.end();
  }
  if (!session) {
    res.writeHead(302, { Location: '/login' });
    return res.end();
  }
  if (url.pathname === '/admin') {
    if (!session.roles.includes('responsable')) {
      res.writeHead(403, { 'Content-Type': 'text/plain; charset=utf-8' });
      return res.end('Réservé aux responsables');
    }
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    return res.end(`<h1>Administration</h1><p>${demandes.length} demande(s)</p>`);
  }
  res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
  res.end(`<h1>Suivi des demandes</h1><p>Connecté : ${echapper(session.email)}</p>
<ul>${demandes.map(d => `<li>${echapper(d.titre)}</li>`).join('')}</ul><a href="/logout">Se déconnecter</a>`);
}).listen(PORT, () => console.log(`Suivi des demandes sur ${APP_URL}`));

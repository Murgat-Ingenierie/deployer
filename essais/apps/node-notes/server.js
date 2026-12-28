const http = require('http');
const fs = require('fs');

const FICHIER = '/tmp/notes.json';
const lire = () => (fs.existsSync(FICHIER) ? JSON.parse(fs.readFileSync(FICHIER, 'utf8')) : []);
const echapper = t => t.replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`);

http.createServer((req, res) => {
  if (req.url === '/healthz') return res.end('ok');
  if (req.method === 'POST') {
    let corps = '';
    req.on('data', m => { corps += m; });
    return req.on('end', () => {
      fs.writeFileSync(FICHIER, JSON.stringify([...lire(), new URLSearchParams(corps).get('note') || '']));
      res.writeHead(303, { Location: '/' }).end();
    });
  }
  res.setHeader('Content-Type', 'text/html; charset=utf-8');
  res.end(`<!doctype html><html lang="fr"><title>Notes</title><h1>Notes d'équipe</h1><ul>${lire().map(n => `<li>${echapper(n)}</li>`).join('')}</ul>
<form method="post"><input name="note" required><button>Ajouter</button></form></html>`);
}).listen(process.env.PORT || 8080);

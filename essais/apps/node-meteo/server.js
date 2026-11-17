const express = require('express');

const app = express();
const KEY = process.env.METEO_API_KEY;

app.use(express.static('public'));

app.get('/api/meteo', async (req, res) => {
  const ville = req.query.ville || 'Lyon';
  if (!KEY) return res.status(503).json({ erreur: 'METEO_API_KEY manquante' });
  const r = await fetch(
    `https://api.openweathermap.org/data/2.5/weather?q=${encodeURIComponent(ville)}&units=metric&lang=fr&appid=${KEY}`
  );
  res.status(r.status).json(await r.json());
});

app.listen(3000, () => console.log('Météo sur http://localhost:3000'));

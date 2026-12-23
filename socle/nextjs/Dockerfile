# Image de l'app (zone socle). Le réseau ne sert qu'à « npm ci » (paquets du verrou, aucun script d'installation).
FROM node:26.15.1-trixie-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS paquets
WORKDIR /app
COPY package.json package-lock.json .npmrc ./
RUN npm ci

FROM paquets AS construction
COPY . .
RUN --network=none node_modules/.bin/next build && cp -r .next/static .next/standalone/.next/static

# Contrôles : ESLint, tsc et tests, lancés par controler.sh sans réseau.
FROM construction AS tests
USER 10001:10001

FROM node:26.15.1-trixie-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS final
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=8080
WORKDIR /app
COPY --from=construction /app/.next/standalone ./
RUN rm -rf /usr/local/lib/node_modules /opt/yarn* && mkdir -m 700 /data && chown 10001:10001 /data
USER 10001:10001
EXPOSE 8080
CMD ["node", "server.js"]

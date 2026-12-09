// Package sanscookie retire des requêtes les cookies dont le nom commence par un préfixe (le cookie
// de session de la plateforme) : l'app ne le reçoit pas, donc ne peut pas le rejouer ailleurs
// (tableau, autres apps) au nom de la personne. Placé après forwardAuth, qui l'a déjà vérifié.
// Avec memeOrigine : refuse (403) une écriture ou une WebSocket lancée par une autre page que celles
// de l'app. Toutes les apps sont du même site (charlesmurgat.com) : SameSite laisse partir le cookie
// de session, et une app pourrait sinon agir sur une autre au nom de la personne qui la visite.
package sanscookie

import (
	"context"
	"fmt"
	"net/http"
	"strings"
)

type Config struct {
	Prefixe     string `json:"prefixe,omitempty"`
	MemeOrigine bool   `json:"memeOrigine,omitempty"`
}

func CreateConfig() *Config { return &Config{} }

type sansCookie struct {
	suivant     http.Handler
	prefixe     string
	memeOrigine bool
}

func New(_ context.Context, suivant http.Handler, config *Config, _ string) (http.Handler, error) {
	if config.Prefixe == "" && !config.MemeOrigine {
		return nil, fmt.Errorf("sanscookie : prefixe ou memeOrigine manquant")
	}
	return &sansCookie{suivant: suivant, prefixe: config.Prefixe, memeOrigine: config.MemeOrigine}, nil
}

// deLApp : simple lecture, ou requête d'une page de l'app elle-même. Sans Sec-Fetch-Site (ancien
// navigateur), l'en-tête Origin tranche ; sans l'un ni l'autre, ce n'est pas un navigateur (webhook).
func deLApp(req *http.Request) bool {
	lecture := req.Method == http.MethodGet || req.Method == http.MethodHead || req.Method == http.MethodOptions
	if lecture && req.Header.Get("Upgrade") == "" {
		return true
	}
	if site := req.Header.Get("Sec-Fetch-Site"); site != "" {
		return site == "same-origin" || site == "none" // none : lancée par la personne (favori, adresse tapée)
	}
	origine := req.Header.Get("Origin")
	return origine == "" || origine == "https://"+req.Host
}

func (s *sansCookie) ServeHTTP(rw http.ResponseWriter, req *http.Request) {
	if s.memeOrigine && !deLApp(req) {
		http.Error(rw, "requête lancée depuis une autre page que celles de l'app : refusée", http.StatusForbidden)
		return
	}
	if s.prefixe == "" {
		s.suivant.ServeHTTP(rw, req)
		return
	}
	var gardes []string
	for _, ligne := range req.Header.Values("Cookie") {
		for _, morceau := range strings.Split(ligne, ";") {
			morceau = strings.TrimSpace(morceau)
			if morceau != "" && !strings.HasPrefix(morceau, s.prefixe) {
				gardes = append(gardes, morceau)
			}
		}
	}
	req.Header.Del("Cookie")
	if len(gardes) > 0 {
		req.Header.Set("Cookie", strings.Join(gardes, "; "))
	}
	s.suivant.ServeHTTP(rw, req)
}

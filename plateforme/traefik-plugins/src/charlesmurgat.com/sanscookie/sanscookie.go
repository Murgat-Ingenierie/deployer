// Package sanscookie retire des requêtes les cookies dont le nom commence par un préfixe (le cookie
// de session de la plateforme) : l'app ne le reçoit pas, donc ne peut pas le rejouer ailleurs
// (tableau, autres apps) au nom de la personne. Placé après forwardAuth, qui l'a déjà vérifié.
package sanscookie

import (
	"context"
	"fmt"
	"net/http"
	"strings"
)

type Config struct {
	Prefixe string `json:"prefixe,omitempty"`
}

func CreateConfig() *Config { return &Config{} }

type sansCookie struct {
	suivant http.Handler
	prefixe string
}

func New(_ context.Context, suivant http.Handler, config *Config, _ string) (http.Handler, error) {
	if config.Prefixe == "" { // sans préfixe, tous les cookies des apps disparaîtraient
		return nil, fmt.Errorf("sanscookie : prefixe manquant")
	}
	return &sansCookie{suivant: suivant, prefixe: config.Prefixe}, nil
}

func (s *sansCookie) ServeHTTP(rw http.ResponseWriter, req *http.Request) {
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

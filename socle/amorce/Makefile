# Commandes de l'amorce (fournies par le socle : ne pas modifier). « make » seul affiche l'aide.

# Aucune règle ni variable implicite de make : un fichier du dépôt (s.Makefile, RCS/Makefile,v...)
# ne fait jamais refaire le Makefile ni lancer un programme (MAKEFLAGS pour GNU make 4 ;
# « .SUFFIXES: » et « Makefile: ; » aussi pour GNU make 3.81, celui de macOS).
MAKEFLAGS += --no-builtin-rules --no-builtin-variables
.SUFFIXES:
Makefile: ;

SHELL := /bin/sh
.DEFAULT_GOAL := aide
PYTHON := python3

.PHONY: aide proposer

aide:
	@echo "make proposer   lit docs/cadrage.toml, propose la stack de l'app et l'écrit dans"
	@echo "                docs/proposition.toml, puis dit la suite"

proposer:
	$(PYTHON) -I -B .amorce/choisir.py --proposer

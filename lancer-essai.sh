#!/bin/sh
# Version d'essai sur un Mac ou sous Linux : familles inventées, dans le dossier « donnees-essai ».
cd "$(dirname "$0")" || exit 1
export CHIVALET_DONNEES="$PWD/donnees-essai"
export CHIVALET_URL="http://127.0.0.1:8000"
if [ ! -x .venv/bin/python ]; then
  echo "Première fois : installation de l'appli, patientez une minute…"
  python3 -m venv .venv || { echo "Python 3 est nécessaire (https://www.python.org)."; exit 1; }
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -r requirements.txt || .venv/bin/python -m pip install --quiet .
  cp requirements.txt .venv/requirements-installe.txt
fi
# Après une mise à jour de l'appli : on installe seulement si les composants ont changé (rare).
if ! cmp -s requirements.txt .venv/requirements-installe.txt; then
  echo "Mise à jour des composants de l'appli…"
  .venv/bin/python -m pip install --quiet -r requirements.txt && cp requirements.txt .venv/requirements-installe.txt
fi
[ -f "$CHIVALET_DONNEES/chivalet.db" ] || .venv/bin/python -m chivalet donnees-exemple
echo "L'appli tourne sur http://127.0.0.1:8000 (Ctrl+C pour arrêter). Mot de passe des comptes d'essai : essai-chivalet"
( sleep 2; (command -v open >/dev/null && open http://127.0.0.1:8000) || (command -v xdg-open >/dev/null && xdg-open http://127.0.0.1:8000) ) >/dev/null 2>&1 &
exec .venv/bin/python -m chivalet demarrer

#!/bin/sh
# Startet den Bot samt Oberflaeche. Beim ersten Mal wird im Ordner .venv eine eigene
# Python-Umgebung angelegt; am Python des Systems wird nichts veraendert.
cd "$(dirname "$0")" || exit 1
if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
  echo "Erster Start: Python-Umgebung wird eingerichtet, das dauert etwas ..."
  if ! python3 -m venv .venv; then
    echo "Das hat nicht geklappt. Gebraucht wird Python ab 3.10; unter Ubuntu/Debian" >&2
    echo "zusaetzlich das Paket python3-venv (sudo apt install python3-venv)." >&2
    exit 1
  fi
fi
.venv/bin/python -m pip install -q -r requirements.txt || exit 1
exec .venv/bin/python -m ixbot.dashboard "$@"

#!/usr/bin/env bash
# Script de build para Render
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate
python manage.py cargar_paises

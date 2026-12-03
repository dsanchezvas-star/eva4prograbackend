import csv
from pathlib import Path

from django.core.management.base import BaseCommand

from clima.models import Pais


class Command(BaseCommand):
    help = "Carga (o actualiza) los países desde clima/data/paises.csv"

    def handle(self, *args, **options):
        ruta = Path(__file__).resolve().parents[2] / "data" / "paises.csv"
        creados = 0
        with open(ruta, encoding="utf-8", newline="") as f:
            for fila in csv.DictReader(f):
                _, nuevo = Pais.objects.update_or_create(
                    iso2=fila["iso2"],
                    defaults={
                        "nombre": fila["nombre"],
                        "capital": fila["capital"],
                        "latitud": float(fila["latitud"]),
                        "longitud": float(fila["longitud"]),
                    },
                )
                creados += nuevo
        self.stdout.write(self.style.SUCCESS(f"Países cargados ({creados} nuevos)."))

from django.core.management.base import BaseCommand

from clima.services import actualizar_temperaturas


class Command(BaseCommand):
    help = "Consulta los proveedores meteorológicos y guarda la temperatura de cada país"

    def handle(self, *args, **options):
        n = actualizar_temperaturas()
        self.stdout.write(self.style.SUCCESS(f"{n} lecturas guardadas."))

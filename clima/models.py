from django.conf import settings
from django.db import models


class Pais(models.Model):
    """País con las coordenadas de su capital (de ahí se consulta el clima)."""
    iso2 = models.CharField(max_length=2, unique=True)
    nombre = models.CharField(max_length=100)
    capital = models.CharField(max_length=100)
    latitud = models.FloatField()
    longitud = models.FloatField()

    class Meta:
        ordering = ["nombre"]
        verbose_name_plural = "países"

    def __str__(self):
        return f"{self.nombre} ({self.iso2})"


class LecturaTemperatura(models.Model):
    """Cada consulta al servicio del clima se guarda como una lectura (historial)."""
    pais = models.ForeignKey(Pais, on_delete=models.CASCADE, related_name="lecturas")
    temperatura_c = models.FloatField()
    viento_kmh = models.FloatField(null=True, blank=True)
    consultada_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-consultada_en"]

    def __str__(self):
        return f"{self.pais.nombre}: {self.temperatura_c} °C"


class Favorito(models.Model):
    """País marcado por un usuario. Los permisos por objeto los gestiona Guardian."""
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favoritos"
    )
    pais = models.ForeignKey(Pais, on_delete=models.CASCADE, related_name="favoritos")
    nota = models.CharField(max_length=200, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en"]
        constraints = [
            models.UniqueConstraint(fields=["usuario", "pais"], name="favorito_unico")
        ]

    def __str__(self):
        return f"{self.usuario} -> {self.pais}"

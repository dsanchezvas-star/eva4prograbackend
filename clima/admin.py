from django.contrib import admin
from guardian.admin import GuardedModelAdmin

from .models import Favorito, LecturaTemperatura, Pais


@admin.register(Pais)
class PaisAdmin(admin.ModelAdmin):
    list_display = ("nombre", "iso2", "capital", "latitud", "longitud")
    search_fields = ("nombre", "iso2", "capital")


@admin.register(LecturaTemperatura)
class LecturaAdmin(admin.ModelAdmin):
    list_display = ("pais", "temperatura_c", "viento_kmh", "consultada_en")
    list_filter = ("pais",)


@admin.register(Favorito)
class FavoritoAdmin(GuardedModelAdmin):
    list_display = ("usuario", "pais", "nota", "creado_en")

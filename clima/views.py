import hashlib
import logging
import re

from django.core.cache import cache
from django.db import IntegrityError
from guardian.shortcuts import assign_perm, get_objects_for_user
from rest_framework import generics, permissions, status, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
import requests

from . import services
from .models import Favorito, Pais
from .permissions import PermisoObjetoGuardian
from .serializers import (
    FavoritoSerializer,
    PaisDetalleSerializer,
    RegistroSerializer,
    TemperaturaPaisSerializer,
)

logger = logging.getLogger(__name__)
TEMPERATURAS_REFRESH_PAUSA = "clima:temperaturas:metno-refresh-pause"
TEMPERATURAS_REFRESH_PAUSA_SEGUNDOS = 6 * 60 * 60


class RegistroView(generics.CreateAPIView):
    """POST /api/auth/registro/ - crea un usuario nuevo."""
    serializer_class = RegistroSerializer
    permission_classes = [permissions.AllowAny]


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def temperaturas(request):
    """
    GET /api/temperaturas/ - temperatura actual de todos los países o de una selección.
    Se puede filtrar con ?paises=CL,AR. Los países seleccionados se refrescan si hace falta.
    """
    codigos = request.query_params.get("paises")
    if codigos is None:
        paises = list(Pais.objects.all())
    else:
        codigos = [codigo.strip().upper() for codigo in codigos.split(",")]
        if not codigos or any(re.fullmatch(r"[A-Z]{2}", codigo) is None for codigo in codigos):
            return Response(
                {"detalle": "El parámetro paises debe contener códigos ISO2 separados por comas."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        paises = list(Pais.objects.filter(iso2__in=set(codigos)))
        if not paises:
            return Response(
                {"detalle": "No se encontraron países para los códigos indicados."},
                status=status.HTTP_400_BAD_REQUEST,
            )

    codigos_seleccionados = [pais.iso2 for pais in paises]
    clave_pausa = TEMPERATURAS_REFRESH_PAUSA + ":" + hashlib.sha256(
        ",".join(sorted(codigos_seleccionados)).encode("ascii")
    ).hexdigest()
    if services.datos_desactualizados(paises) and cache.add(
        clave_pausa,
        True,
        timeout=TEMPERATURAS_REFRESH_PAUSA_SEGUNDOS,
    ):
        try:
            cantidad = services.actualizar_temperaturas(paises)
        except (requests.RequestException, ValueError):
            logger.exception(
                "No se pudieron actualizar las temperaturas desde ninguno de los proveedores."
            )
        else:
            if not cantidad:
                logger.error("Ningún proveedor devolvió lecturas de temperatura.")
    datos = services.paises_con_temperatura().filter(
        iso2__in=codigos_seleccionados,
        temperatura_c__isnull=False,
    )
    if not datos.exists():
        logger.error("No hay temperaturas disponibles después de consultar los proveedores meteorológicos.")
        return Response(
            {"detalle": "No hay temperaturas disponibles en este momento."},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    return Response(TemperaturaPaisSerializer(datos, many=True).data)


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def pais_detalle(request, iso2):
    """GET /api/paises/<iso2>/ - un país con su historial reciente."""
    pais = get_object_or_404(services.paises_con_temperatura(), iso2=iso2.upper())
    return Response(PaisDetalleSerializer(pais).data)


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def temperaturas_regionales(request, iso2):
    """GET /api/paises/<iso2>/regiones/ - límites y clima regional (requiere cuenta)."""
    pais = get_object_or_404(Pais, iso2=iso2.upper())
    try:
        datos = services.temperaturas_regionales(pais.iso2)
    except requests.RequestException as exc:
        return Response(
            {"detalle": f"No se pudieron consultar los datos regionales: {exc}"},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    except ValueError as exc:
        return Response({"detalle": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
    return Response(datos)


@api_view(["POST"])
@permission_classes([permissions.IsAdminUser])
def actualizar(request):
    """POST /api/temperaturas/actualizar/ - fuerza una consulta nueva (solo staff)."""
    try:
        cantidad = services.actualizar_temperaturas()
    except (requests.RequestException, ValueError) as exc:
        return Response({"detalle": f"Falló el servicio del clima: {exc}"},
                        status=status.HTTP_502_BAD_GATEWAY)
    return Response({"lecturas_guardadas": cantidad})


class FavoritoViewSet(viewsets.ModelViewSet):
    """
    /api/favoritos/ - CRUD de favoritos.
    El listado solo muestra lo que Guardian permite ver al usuario, y cada
    operación sobre un favorito exige el permiso por objeto correspondiente.
    """
    serializer_class = FavoritoSerializer
    permission_classes = [permissions.IsAuthenticated, PermisoObjetoGuardian]

    def get_queryset(self):
        return get_objects_for_user(
            self.request.user, "clima.view_favorito", klass=Favorito
        ).select_related("pais")

    def perform_create(self, serializer):
        favorito = serializer.save(usuario=self.request.user)
        # El creador recibe permisos sobre SU objeto
        for permiso in ("view_favorito", "change_favorito", "delete_favorito"):
            assign_perm(f"clima.{permiso}", self.request.user, favorito)

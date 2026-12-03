"""Consultas a MET Norway Locationforecast con Open-Meteo como respaldo."""
import logging
import json
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import requests
from django.core.cache import cache
from django.conf import settings
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from .models import LecturaTemperatura, Pais

METNO_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
METNO_USER_AGENT = (
    "Clima3D/1.0 (https://clima3d.onrender.com; "
    "https://github.com/dsanchezvas-star/eva4prograbackend)"
)
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
LOTE = 50  # coordenadas por bloque de procesamiento
TOLERANCIA_GEOMETRIA = 0.05
AREA_MINIMA_COMPONENTE = 0.02
logger = logging.getLogger(__name__)


def _consultar_lote(paises):
    """Pide el pronóstico de un bloque de países."""
    coordenadas = [(pais.latitud, pais.longitud) for pais in paises]
    return _consultar_coordenadas(coordenadas)


def _consultar_coordenadas(coordenadas):
    try:
        return _consultar_met_no(coordenadas)
    except (requests.RequestException, ValueError):
        logger.warning(
            "MET Norway falló; se intentará obtener el pronóstico desde Open-Meteo.",
            exc_info=True,
        )
        return _consultar_open_meteo(coordenadas)


def _consultar_met_no(coordenadas):
    resultados = []
    for latitud, longitud in coordenadas:
        respuesta = requests.get(
            METNO_URL,
            params={"lat": round(latitud, 4), "lon": round(longitud, 4)},
            headers={"User-Agent": METNO_USER_AGENT},
            timeout=20,
        )
        respuesta.raise_for_status()
        series = respuesta.json().get("properties", {}).get("timeseries", [])
        if not series:
            raise ValueError("MET Norway no devolvió datos para esta ubicación.")
        datos_actuales = series[0].get("data", {}).get("instant", {}).get("details", {})
        temperatura = datos_actuales.get("air_temperature")
        if temperatura is None:
            raise ValueError("MET Norway no devolvió la temperatura para esta ubicación.")
        viento = datos_actuales.get("wind_speed")
        resultados.append({
            "current": {
                "temperature_2m": temperatura,
                "wind_speed_10m": viento * 3.6 if viento is not None else None,
                "time": series[0].get("time"),
            }
        })
    return resultados


def _consultar_open_meteo(coordenadas):
    if not coordenadas:
        return []
    params = {
        "latitude": ",".join(str(latitud) for latitud, _ in coordenadas),
        "longitude": ",".join(str(longitud) for _, longitud in coordenadas),
        "current": "temperature_2m,wind_speed_10m",
    }
    respuesta = requests.get(OPEN_METEO_URL, params=params, timeout=20)
    respuesta.raise_for_status()
    datos = respuesta.json()
    return datos if isinstance(datos, list) else [datos]


@lru_cache(maxsize=1)
def _datos_capitales_regionales():
    ruta = Path(__file__).resolve().parent / "data" / "capitales_regionales.json"
    return json.loads(ruta.read_text(encoding="utf-8"))


def _punto_en_anillo(longitud, latitud, anillo):
    dentro = False
    anterior = len(anillo) - 1
    for indice, punto in enumerate(anillo):
        x1, y1 = punto[:2]
        x2, y2 = anillo[anterior][:2]
        if (y1 > latitud) != (y2 > latitud):
            interseccion = (x2 - x1) * (latitud - y1) / (y2 - y1) + x1
            if longitud < interseccion:
                dentro = not dentro
        anterior = indice
    return dentro


def _punto_en_geometria(longitud, latitud, geometria):
    tipo = geometria["type"]
    poligonos = [geometria["coordinates"]] if tipo == "Polygon" else geometria["coordinates"]
    for poligono in poligonos:
        if _punto_en_anillo(longitud, latitud, poligono[0]) and not any(
            _punto_en_anillo(longitud, latitud, hueco) for hueco in poligono[1:]
        ):
            return True
    return False


def _rangos_geometria(geometria):
    poligonos = [geometria["coordinates"]] if geometria["type"] == "Polygon" else geometria["coordinates"]
    minimo_longitud = float("inf")
    minimo_latitud = float("inf")
    maximo_longitud = float("-inf")
    maximo_latitud = float("-inf")
    for poligono in poligonos:
        for anillo in poligono:
            for longitud, latitud, *_ in anillo:
                minimo_longitud = min(minimo_longitud, longitud)
                minimo_latitud = min(minimo_latitud, latitud)
                maximo_longitud = max(maximo_longitud, longitud)
                maximo_latitud = max(maximo_latitud, latitud)
    return minimo_longitud, minimo_latitud, maximo_longitud, maximo_latitud


def _reparar_texto(valor):
    try:
        return valor.encode("latin-1").decode("utf-8")
    except (AttributeError, UnicodeEncodeError, UnicodeDecodeError):
        return valor


def _simplificar_segmento(puntos, tolerancia):
    if len(puntos) <= 2:
        return puntos

    conservar = {0, len(puntos) - 1}
    pendientes = [(0, len(puntos) - 1)]
    while pendientes:
        inicio, fin = pendientes.pop()
        x1, y1 = puntos[inicio][:2]
        x2, y2 = puntos[fin][:2]
        dx, dy = x2 - x1, y2 - y1
        longitud_cuadrada = dx * dx + dy * dy
        max_distancia = tolerancia
        indice_maximo = None

        for indice in range(inicio + 1, fin):
            x, y = puntos[indice][:2]
            if longitud_cuadrada:
                proporcion = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / longitud_cuadrada))
                proyeccion_x = x1 + proporcion * dx
                proyeccion_y = y1 + proporcion * dy
                distancia = ((x - proyeccion_x) ** 2 + (y - proyeccion_y) ** 2) ** 0.5
            else:
                distancia = ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
            if distancia > max_distancia:
                max_distancia = distancia
                indice_maximo = indice

        if indice_maximo is not None:
            conservar.add(indice_maximo)
            pendientes.extend(((inicio, indice_maximo), (indice_maximo, fin)))

    return [punto for indice, punto in enumerate(puntos) if indice in conservar]


def _simplificar_anillo(anillo, tolerancia=TOLERANCIA_GEOMETRIA):
    cerrado = anillo[0][:2] == anillo[-1][:2]
    puntos = anillo[:-1] if cerrado else anillo
    if len(puntos) < 4:
        return anillo

    indice_opuesto = max(
        range(1, len(puntos)),
        key=lambda indice: (
            (puntos[indice][0] - puntos[0][0]) ** 2
            + (puntos[indice][1] - puntos[0][1]) ** 2
        ),
    )
    if puntos[indice_opuesto][:2] == puntos[0][:2]:
        return anillo

    primera_parte = _simplificar_segmento(puntos[:indice_opuesto + 1], tolerancia)
    segunda_parte = _simplificar_segmento(
        puntos[indice_opuesto:] + [puntos[0]],
        tolerancia,
    )
    simplificado = primera_parte[:-1] + segunda_parte[:-1]
    if cerrado:
        simplificado.append(simplificado[0])
    if len(simplificado) < (4 if cerrado else 3):
        if tolerancia <= 1e-8:
            return anillo
        return _simplificar_anillo(anillo, tolerancia / 2)
    return simplificado


def _area_anillo(anillo):
    return abs(sum(
        anillo[indice][0] * anillo[indice + 1][1]
        - anillo[indice + 1][0] * anillo[indice][1]
        for indice in range(len(anillo) - 1)
    ) / 2)


def _simplificar_geometria(geometria):
    tipo = geometria["type"]
    def simplificar_poligono(poligono):
        exterior, *huecos = poligono
        return [
            _simplificar_anillo(exterior),
            *(
                _simplificar_anillo(hueco)
                for hueco in huecos
                if _area_anillo(hueco) >= AREA_MINIMA_COMPONENTE
            ),
        ]

    if tipo == "Polygon":
        coordenadas = simplificar_poligono(geometria["coordinates"])
    elif tipo == "MultiPolygon":
        poligonos = [poligono for poligono in geometria["coordinates"] if poligono]
        if not poligonos:
            return {**geometria, "coordinates": []}
        areas = [_area_anillo(poligono[0]) for poligono in poligonos]
        principal = max(range(len(poligonos)), key=areas.__getitem__)
        coordenadas = [
            simplificar_poligono(poligono)
            for indice, poligono in enumerate(poligonos)
            if indice == principal or areas[indice] >= AREA_MINIMA_COMPONENTE
        ]
    else:
        return geometria
    return {**geometria, "coordinates": coordenadas}


def _limites_regionales(iso3):
    clave = f"limites_regionales:v2:{iso3}"
    limites = cache.get(clave)
    if limites is not None:
        return limites

    metadata_response = requests.get(
        f"https://www.geoboundaries.org/api/current/gbOpen/{iso3}/ADM1/",
        timeout=20,
    )
    metadata_response.raise_for_status()
    url_geojson = metadata_response.json().get("simplifiedGeometryGeoJSON")
    if not url_geojson:
        raise ValueError(f"GeoBoundaries no publicó límites regionales para {iso3}.")

    geojson_response = requests.get(url_geojson, timeout=60)
    geojson_response.raise_for_status()
    geojson = json.loads(geojson_response.content.decode("utf-8"))
    limites = geojson.get("features")
    if not isinstance(limites, list):
        raise ValueError(f"GeoBoundaries devolvió límites regionales inválidos para {iso3}.")
    cache.set(clave, limites, 60 * 60 * 24)
    return limites


def temperaturas_regionales(iso2):
    """Devuelve los límites ADM1 y el clima de su capital oficial cuando está disponible."""
    clave = f"temperaturas_regionales:v5:{iso2}"
    resultado_cacheado = cache.get(clave)
    if resultado_cacheado is not None:
        return resultado_cacheado

    datos_capitales = _datos_capitales_regionales()
    iso3 = datos_capitales["iso3_by_iso2"].get(iso2)
    if not iso3:
        raise ValueError(f"No hay código ISO3 disponible para {iso2}.")

    capitales = [
        capital for capital in datos_capitales["regional_capitals"]
        if capital["iso2"] == iso2
    ]
    limites = _limites_regionales(iso3)
    usadas = set()
    regiones = []

    for limite in limites:
        propiedades = limite.get("properties") or {}
        geometria = limite.get("geometry")
        if not geometria or geometria.get("type") not in ("Polygon", "MultiPolygon"):
            continue

        min_lng, min_lat, max_lng, max_lat = _rangos_geometria(geometria)
        candidatas = [
            capital for capital in capitales
            if (capital["lat"], capital["lng"]) not in usadas
            and min_lng <= capital["lng"] <= max_lng
            and min_lat <= capital["lat"] <= max_lat
            and _punto_en_geometria(capital["lng"], capital["lat"], geometria)
        ]
        candidatas.sort(
            key=lambda capital: (
                capital["feature_code"] != "PPLA",
                -capital["population"],
            )
        )
        capital = candidatas[0] if candidatas else None
        if capital:
            usadas.add((capital["lat"], capital["lng"]))

        regiones.append({
            "id": propiedades.get("shapeID") or propiedades.get("shapeName"),
            "nombre": _reparar_texto(propiedades.get("shapeName", "Región")),
            "capital": _reparar_texto(capital["name"]) if capital else None,
            "latitud": capital["lat"] if capital else None,
            "longitud": capital["lng"] if capital else None,
            "temperatura_c": None,
            "viento_kmh": None,
            "actualizada_en": None,
            "geometry": _simplificar_geometria(geometria),
        })

    con_capital = [region for region in regiones if region["capital"]]
    for inicio in range(0, len(con_capital), LOTE):
        lote = con_capital[inicio:inicio + LOTE]
        coordenadas = [(region["latitud"], region["longitud"]) for region in lote]
        datos_clima = _consultar_coordenadas(coordenadas)
        for region, dato in zip(lote, datos_clima):
            actual = dato.get("current") or {}
            region["temperatura_c"] = actual.get("temperature_2m")
            region["viento_kmh"] = actual.get("wind_speed_10m")
            region["actualizada_en"] = actual.get("time")

    resultado = {"iso2": iso2, "iso3": iso3, "regiones": regiones}
    cache.set(clave, resultado, settings.TEMPERATURA_MINUTOS_VIGENCIA * 60)
    return resultado


def actualizar_temperaturas(paises=None):
    """Guarda lecturas para los países indicados; por defecto, para todos."""
    paises = list(Pais.objects.all() if paises is None else paises)
    lecturas = []
    for i in range(0, len(paises), LOTE):
        lote = paises[i:i + LOTE]
        for pais, dato in zip(lote, _consultar_lote(lote)):
            actual = dato.get("current") or {}
            if actual.get("temperature_2m") is None:
                continue
            lecturas.append(
                LecturaTemperatura(
                    pais=pais,
                    temperatura_c=actual["temperature_2m"],
                    viento_kmh=actual.get("wind_speed_10m"),
                )
            )
    LecturaTemperatura.objects.bulk_create(lecturas)
    return len(lecturas)


def datos_desactualizados(paises=None):
    """Indica si al menos un país solicitado no tiene una lectura reciente."""
    limite = timezone.now() - timedelta(minutes=settings.TEMPERATURA_MINUTOS_VIGENCIA)
    paises = list(Pais.objects.all() if paises is None else paises)
    if not paises:
        return False
    recientes = LecturaTemperatura.objects.filter(
        pais__in=paises,
        consultada_en__gte=limite,
    ).values("pais_id").distinct().count()
    return recientes < len(paises)


def paises_con_temperatura():
    """Países con su última temperatura registrada (una sola consulta SQL)."""
    ultima = LecturaTemperatura.objects.filter(pais=OuterRef("pk")).order_by("-consultada_en")
    return Pais.objects.annotate(
        temperatura_c=Subquery(ultima.values("temperatura_c")[:1]),
        viento_kmh=Subquery(ultima.values("viento_kmh")[:1]),
        actualizada_en=Subquery(ultima.values("consultada_en")[:1]),
    )

from unittest.mock import Mock, patch

import requests
from django.core.cache import cache
from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from clima import services
from clima.models import Favorito, LecturaTemperatura, Pais

User = get_user_model()


class ApiClimaTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.chile = Pais.objects.create(iso2="CL", nombre="Chile", capital="Santiago",
                                         latitud=-33.45, longitud=-70.67)
        self.peru = Pais.objects.create(iso2="PE", nombre="Perú", capital="Lima",
                                        latitud=-12.05, longitud=-77.04)
        LecturaTemperatura.objects.create(pais=self.chile, temperatura_c=21.5, viento_kmh=8)

    def _login(self, username, password="ClaveSegura123"):
        r = self.client.post("/api/auth/token/", {"username": username, "password": password})
        self.assertEqual(r.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")

    def test_registro_y_login_jwt(self):
        r = self.client.post("/api/auth/registro/", {"username": "ana", "password": "ClaveSegura123"})
        self.assertEqual(r.status_code, 201)
        self.assertNotIn("password", r.data)
        self._login("ana")

    def test_temperaturas_publicas_en_json(self):
        with patch("clima.views.services.datos_desactualizados", return_value=False):
            r = self.client.get("/api/temperaturas/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data), 1)  # Perú no tiene lectura aún
        self.assertEqual(r.data[0]["iso2"], "CL")
        self.assertEqual(r.data[0]["temperatura_c"], 21.5)

    def test_temperaturas_filtra_y_actualiza_solo_paises_solicitados(self):
        LecturaTemperatura.objects.create(pais=self.peru, temperatura_c=25, viento_kmh=3)
        with (
            patch("clima.views.services.datos_desactualizados", return_value=True) as vencidos,
            patch("clima.views.services.actualizar_temperaturas", return_value=0) as actualizar,
        ):
            response = self.client.get("/api/temperaturas/?paises=CL")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([pais["iso2"] for pais in response.data], ["CL"])
        vencidos.assert_called_once_with([self.chile])
        actualizar.assert_called_once_with([self.chile])

    def test_temperaturas_rechaza_codigos_iso2_invalidos(self):
        response = self.client.get("/api/temperaturas/?paises=CL,123")
        self.assertEqual(response.status_code, 400)

    def test_temperaturas_usa_datos_guardados_si_falla_met_no(self):
        with (
            patch("clima.views.services.datos_desactualizados", return_value=True),
            patch(
                "clima.views.services.actualizar_temperaturas",
                side_effect=requests.Timeout,
            ),
            self.assertLogs("clima.views", level="ERROR"),
        ):
            response = self.client.get("/api/temperaturas/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]["iso2"], "CL")
        self.assertEqual(response.data[0]["temperatura_c"], 21.5)

    def test_temperaturas_informa_error_si_no_hay_datos_guardados(self):
        LecturaTemperatura.objects.all().delete()
        with (
            patch("clima.views.services.datos_desactualizados", return_value=True),
            patch(
                "clima.views.services.actualizar_temperaturas",
                side_effect=requests.Timeout,
            ) as actualizar,
            self.assertLogs("clima.views", level="ERROR"),
        ):
            response = self.client.get("/api/temperaturas/")
            segundo_intento = self.client.get("/api/temperaturas/")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(segundo_intento.status_code, 502)
        actualizar.assert_called_once()
        self.assertEqual(
            response.data,
            {"detalle": "No hay temperaturas disponibles en este momento."},
        )

    def test_detalle_pais(self):
        r = self.client.get("/api/paises/cl/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data["historial"]), 1)

    def test_temperaturas_regionales_requieren_cuenta(self):
        with patch("clima.views.services.temperaturas_regionales") as consultar:
            self.assertEqual(self.client.get("/api/paises/CL/regiones/").status_code, 401)
            consultar.assert_not_called()

            User.objects.create_user("ana", password="ClaveSegura123")
            self._login("ana")
            consultar.return_value = {"iso2": "CL", "regiones": []}
            response = self.client.get("/api/paises/CL/regiones/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["iso2"], "CL")
        consultar.assert_called_once_with("CL")

    def test_repara_nombres_regionales_con_utf8_mal_decodificado(self):
        from clima.services import _reparar_texto

        self.assertEqual(_reparar_texto("RegiÃ³n del BÃ­o-BÃ­o"), "Región del Bío-Bío")

    def test_simplifica_geometrias_regionales_preservando_anillos_y_componentes(self):
        from clima.services import _rangos_geometria, _simplificar_geometria

        def anillo_rectangular(x0, y0, x1, y1):
            puntos = []
            for indice in range(101):
                proporcion = indice / 100
                puntos.append([x0 + (x1 - x0) * proporcion, y0])
            for indice in range(1, 101):
                proporcion = indice / 100
                puntos.append([x1, y0 + (y1 - y0) * proporcion])
            for indice in range(1, 101):
                proporcion = indice / 100
                puntos.append([x1 - (x1 - x0) * proporcion, y1])
            for indice in range(1, 100):
                proporcion = indice / 100
                puntos.append([x0, y1 - (y1 - y0) * proporcion])
            puntos.append(puntos[0])
            return puntos

        exterior = anillo_rectangular(0, 0, 1, 1)
        hueco = anillo_rectangular(0.2, 0.2, 0.4, 0.4)
        isla_pequena = anillo_rectangular(4, 4, 4.001, 4.001)
        geometria = {
            "type": "MultiPolygon",
            "coordinates": [
                [exterior, hueco],
                [anillo_rectangular(2, 2, 3, 3)],
                [isla_pequena],
            ],
        }

        self.assertEqual(_rangos_geometria(geometria), (0, 0, 4.001, 4.001))
        simplificada = _simplificar_geometria(geometria)
        anillos = [anillo for poligono in simplificada["coordinates"] for anillo in poligono]
        self.assertEqual(len(simplificada["coordinates"]), 2)
        self.assertEqual(len(anillos), 3)
        self.assertTrue(all(anillo[0] == anillo[-1] for anillo in anillos))
        self.assertLess(sum(map(len, anillos)), sum(
            len(anillo) for poligono in geometria["coordinates"] for anillo in poligono
        ))
        self.assertEqual(
            len(_simplificar_geometria({
                "type": "Polygon",
                "coordinates": [isla_pequena, hueco],
            })["coordinates"]),
            1,
        )

    def test_favoritos_requieren_login(self):
        self.assertEqual(self.client.get("/api/favoritos/").status_code, 401)

    def test_guardian_aisla_favoritos_entre_usuarios(self):
        User.objects.create_user("ana", password="ClaveSegura123")
        User.objects.create_user("beto", password="ClaveSegura123")

        self._login("ana")
        r = self.client.post("/api/favoritos/", {"pais": "CL", "nota": "mi país"})
        self.assertEqual(r.status_code, 201)
        fav_id = r.data["id"]
        self.assertEqual(len(self.client.get("/api/favoritos/").data), 1)

        # duplicado -> 400
        self.assertEqual(self.client.post("/api/favoritos/", {"pais": "CL"}).status_code, 400)

        self._login("beto")
        self.assertEqual(len(self.client.get("/api/favoritos/").data), 0)
        self.assertEqual(self.client.get(f"/api/favoritos/{fav_id}/").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/favoritos/{fav_id}/").status_code, 404)
        self.assertTrue(Favorito.objects.filter(pk=fav_id).exists())

        self._login("ana")
        self.assertEqual(self.client.patch(f"/api/favoritos/{fav_id}/", {"nota": "editada"}).status_code, 200)
        self.assertEqual(self.client.delete(f"/api/favoritos/{fav_id}/").status_code, 204)

    def test_actualizar_solo_staff(self):
        User.objects.create_user("ana", password="ClaveSegura123")
        User.objects.create_superuser("admin", password="ClaveSegura123")
        self.assertEqual(self.client.post("/api/temperaturas/actualizar/").status_code, 401)
        self._login("ana")
        self.assertEqual(self.client.post("/api/temperaturas/actualizar/").status_code, 403)
        self._login("admin")
        with patch("clima.views.services.actualizar_temperaturas", return_value=2):
            r = self.client.post("/api/temperaturas/actualizar/")
        self.assertEqual(r.data, {"lecturas_guardadas": 2})

    def test_servicio_actualiza_temperaturas_de_lote(self):
        LecturaTemperatura.objects.all().delete()
        respuesta = [{"current": {"temperature_2m": 10.0, "wind_speed_10m": 5.0}},
                     {"current": {"temperature_2m": 25.0, "wind_speed_10m": 3.0}}]
        with patch("clima.services._consultar_lote", return_value=respuesta):
            self.assertEqual(services.actualizar_temperaturas(), 2)
        self.assertEqual(LecturaTemperatura.objects.count(), 2)

    def test_servicio_met_no_parsea_temperatura_y_convierte_viento(self):
        respuesta = Mock()
        respuesta.json.return_value = {
            "properties": {
                "timeseries": [{
                    "time": "2026-12-03T19:00:00Z",
                    "data": {
                        "instant": {
                            "details": {
                                "air_temperature": 19.2,
                                "wind_speed": 2.5,
                            }
                        }
                    },
                }]
            }
        }
        with patch("clima.services.requests.get", return_value=respuesta) as obtener:
            datos = services._consultar_coordenadas([(-33.451234, -70.678912)])
        self.assertEqual(datos[0]["current"]["temperature_2m"], 19.2)
        self.assertEqual(datos[0]["current"]["wind_speed_10m"], 9.0)
        self.assertEqual(datos[0]["current"]["time"], "2026-12-03T19:00:00Z")
        obtener.assert_called_once_with(
            services.METNO_URL,
            params={"lat": -33.4512, "lon": -70.6789},
            headers={"User-Agent": services.METNO_USER_AGENT},
            timeout=20,
        )

    def test_servicio_usa_open_meteo_si_met_no_falla(self):
        coordenadas = [(-33.45, -70.67)]
        respuesta = [{"current": {"temperature_2m": 18.0, "wind_speed_10m": 7.0}}]
        with (
            patch(
                "clima.services._consultar_met_no",
                side_effect=requests.HTTPError("429 Too Many Requests"),
            ) as met_no,
            patch("clima.services._consultar_open_meteo", return_value=respuesta) as open_meteo,
            self.assertLogs("clima.services", level="WARNING"),
        ):
            resultado = services._consultar_coordenadas(coordenadas)
        self.assertEqual(resultado, respuesta)
        met_no.assert_called_once_with(coordenadas)
        open_meteo.assert_called_once_with(coordenadas)

    def test_open_meteo_normaliza_respuesta_de_una_coordenada(self):
        respuesta = Mock()
        respuesta.json.return_value = {"current": {"temperature_2m": 18.0}}
        coordenadas = [(-33.45, -70.67)]
        with patch("clima.services.requests.get", return_value=respuesta):
            datos = services._consultar_open_meteo(coordenadas)
        self.assertEqual(datos, [{"current": {"temperature_2m": 18.0}}])

    def test_servicio_actualiza_temperaturas_solo_para_paises_solicitados(self):
        with patch(
            "clima.services._consultar_lote",
            return_value=[{"current": {"temperature_2m": 12.0, "wind_speed_10m": 4.0}}],
        ) as consultar:
            cantidad = services.actualizar_temperaturas([self.peru])
        self.assertEqual(cantidad, 1)
        consultar.assert_called_once_with([self.peru])
        self.assertEqual(LecturaTemperatura.objects.filter(pais=self.peru).count(), 1)

    def test_datos_desactualizados_considera_solo_paises_solicitados(self):
        self.assertFalse(services.datos_desactualizados([self.chile]))
        self.assertTrue(services.datos_desactualizados([self.peru]))

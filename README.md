# Clima3D – API REST + globo 3D de temperaturas

Evaluación Sumativa N°4 · Programación Back End · INACAP Sede Maipú · Primavera 2026
Autor: David Sanchez

Globo 3D interactivo (Globe.gl, sin clave de API) que muestra el **pronóstico de temperatura más reciente para la capital de cada país** (196 países)
y a Santa volando alrededor del planeta,
servido por una API REST hecha con Django REST Framework.

| Requisito de la evaluación | Dónde está |
|---|---|
| Django REST Framework | `clima/views.py`, `serializers.py`, `urls.py` (ViewSet + router) |
| Simple JWT | `/api/auth/token/` y `/api/auth/token/refresh/` (config en `config/settings.py`) |
| Django Guardian | `clima/permissions.py` + `FavoritoViewSet`: permisos por objeto sobre cada favorito |
| Globo 3D | **Globe.gl** (biblioteca de código abierto, sin clave de API) en `clima/templates/clima/mapa.html` |
| Datos de clima | MET Norway Locationforecast con Open-Meteo como respaldo en `clima/services.py` |
| Deploy en Render | `render.yaml` + `build.sh` |

## Ejecutar en local

```bash
python -m venv venv
venv\Scripts\activate            # Windows  (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
python manage.py cargar_paises          # carga los 196 países
python manage.py actualizar_temperaturas # opcional: primera consulta de clima
python manage.py createsuperuser
python manage.py runserver
```

Abrir http://127.0.0.1:8000/ (mapa) · http://127.0.0.1:8000/api/temperaturas/ (JSON).
Tests: `python manage.py test`

El globo 3D no requiere clave ni cuota: Globe.gl carga desde un CDN y los límites geográficos se obtienen de Natural Earth. Se necesita conexión a internet para cargar esos recursos.
El mapa y las temperaturas de capitales son públicos. Para ver los límites y temperaturas de las regiones se debe crear una cuenta e iniciar sesión.

## Endpoints

Base: `https://TU-APP.onrender.com`. Las respuestas son JSON.

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| POST | `/api/auth/registro/` | público | Crea usuario. Body: `{"username","email","password"}` (clave de 8+ caracteres) |
| POST | `/api/auth/token/` | público | Login. Body: `{"username","password"}` → `{"access","refresh"}` |
| POST | `/api/auth/token/refresh/` | público | Body: `{"refresh"}` → nuevo `access` |
| GET | `/api/temperaturas/?paises=CL,AR` | público | Pronóstico de temperatura para los códigos ISO2 indicados; omite `paises` para consultar todos. Refresca datos cada 6 horas |
| GET | `/api/paises/<ISO2>/` | público | Un país + últimas 24 lecturas. Ej: `/api/paises/CL/` |
| GET | `/api/paises/<ISO2>/regiones/` | JWT | Límites y pronósticos regionales (GeoBoundaries, GeoNames y proveedores meteorológicos) |
| POST | `/api/temperaturas/actualizar/` | solo staff | Fuerza una nueva consulta a los proveedores meteorológicos |
| GET/POST | `/api/favoritos/` | JWT | Lista tus favoritos / agrega uno. Body: `{"pais":"CL","nota":"opcional"}` |
| GET/PATCH/DELETE | `/api/favoritos/<id>/` | JWT + permiso Guardian | Solo el dueño puede ver, editar o borrar su favorito |

Autenticación: enviar `Authorization: Bearer <access>`.

Ejemplo con curl:
```bash
curl -X POST $URL/api/auth/token/ -H "Content-Type: application/json" -d '{"username":"ana","password":"ClaveSegura123"}'
curl $URL/api/favoritos/ -H "Authorization: Bearer <access>"
curl -X POST $URL/api/favoritos/ -H "Authorization: Bearer <access>" -H "Content-Type: application/json" -d '{"pais":"CL"}'
```

Códigos: `200/201` ok · `204` borrado · `400` datos inválidos · `401` sin token · `403` sin permiso · `404` no existe o no es tuyo · `502` servicio externo no disponible.

Los límites regionales se consultan desde [GeoBoundaries](https://www.geoboundaries.org/) y las capitales regionales se incluyen desde [GeoNames](https://www.geonames.org/) bajo CC BY 4.0. El pronóstico meteorológico usa primero [MET Norway](https://api.met.no/) y, si falla, [Open-Meteo](https://open-meteo.com/). Ambos proveedores no requieren clave para estas consultas; los datos se almacenan seis horas. MET Norway requiere identificación en el User-Agent y atribución bajo [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Deploy en Render (PPT 4)
1. Sube el proyecto a GitHub.
2. En Render: **New → Blueprint** y elige el repositorio (usa `render.yaml`: crea el servicio web y la base PostgreSQL).
3. Cuando termine el deploy, abre una **Shell** (o usa `python manage.py createsuperuser` en local contra la base) para crear el administrador.
4. Prueba `https://TU-APP.onrender.com/` y `/api/temperaturas/`. En el plan gratuito la primera carga tras inactividad tarda ~1 minuto.

Si prefieres no usar Blueprint: **New → Web Service**, build command `./build.sh`, start command `gunicorn config.wsgi:application`, y variables `DEBUG=False`, `SECRET_KEY`, `DATABASE_URL`.

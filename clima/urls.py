from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import views

router = DefaultRouter()
router.register("favoritos", views.FavoritoViewSet, basename="favorito")

urlpatterns = [
    path("auth/registro/", views.RegistroView.as_view(), name="registro"),
    path("auth/token/", TokenObtainPairView.as_view(), name="token"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("temperaturas/", views.temperaturas, name="temperaturas"),
    path("temperaturas/actualizar/", views.actualizar, name="actualizar"),
    path("paises/<str:iso2>/regiones/", views.temperaturas_regionales, name="pais-regiones"),
    path("paises/<str:iso2>/", views.pais_detalle, name="pais-detalle"),
    path("", include(router.urls)),
]

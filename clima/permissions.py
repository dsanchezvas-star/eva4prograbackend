from rest_framework.permissions import BasePermission

MAPA_METODO_PERMISO = {
    "GET": "view_favorito",
    "HEAD": "view_favorito",
    "OPTIONS": "view_favorito",
    "PUT": "change_favorito",
    "PATCH": "change_favorito",
    "DELETE": "delete_favorito",
}


class PermisoObjetoGuardian(BasePermission):
    """Autoriza sobre un objeto concreto usando los permisos por objeto de Guardian."""

    def has_object_permission(self, request, view, obj):
        permiso = MAPA_METODO_PERMISO.get(request.method)
        return bool(permiso) and request.user.has_perm(f"clima.{permiso}", obj)

from rest_framework.exceptions import PermissionDenied


def get_current_tenant(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        raise PermissionDenied("Autenticação necessária para identificar o restaurante.")
    tenant = getattr(user, "restaurant", None)
    if tenant is None:
        raise PermissionDenied("Usuário sem restaurante associado.")
    return tenant

from django.db import models


class TenantScopedQuerySet(models.QuerySet):
    def for_user(self, user):
        if not getattr(user, "is_authenticated", False):
            return self.none()
        tenant_id = getattr(user, "restaurant_id", None)
        if tenant_id is None:
            return self.none()
        return self.filter(restaurant_id=tenant_id)

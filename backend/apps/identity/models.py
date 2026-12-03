from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


class UserManager(BaseUserManager):
    use_in_migrations = True

    @staticmethod
    def normalize_address(email):
        return email.strip().casefold()

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("O e-mail é obrigatório.")
        user = self.model(email=self.normalize_address(email), **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.ADMIN)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("Superusuários precisam ser staff e superusuários.")
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrador"
        MANAGER = "manager", "Gerente"
        ATTENDANT = "attendant", "Atendente"

    email = models.EmailField(max_length=254, unique=True)
    full_name = models.CharField(max_length=180, blank=True)
    restaurant = models.ForeignKey(
        "tenants.Restaurant", on_delete=models.PROTECT, related_name="users"
    )
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.ATTENDANT)
    is_active = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="identity_user_email_ci_unique"),
        ]
        ordering = ("email", "id")

    def clean(self):
        super().clean()
        if self.email:
            self.email = UserManager.normalize_address(self.email)

    def save(self, *args, **kwargs):
        if self.email:
            self.email = UserManager.normalize_address(self.email)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email


class Invitation(models.Model):
    email = models.EmailField(max_length=254)
    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.PROTECT)
    role = models.CharField(max_length=16, choices=User.Role.choices)
    token_digest = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="sent_invitations"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                "restaurant",
                condition=Q(consumed_at__isnull=True, revoked_at__isnull=True),
                name="identity_invite_email_tenant_ci_unique",
            )
        ]

    def is_usable(self):
        return (
            self.consumed_at is None
            and self.revoked_at is None
            and self.expires_at > timezone.now()
        )

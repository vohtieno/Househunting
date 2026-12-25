import random

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    class Role(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        OWNER = "OWNER", "House Owner"
        ADMIN = "ADMIN", "Admin"

    class PaymentMethod(models.TextChoices):
        PAYBILL = "PAYBILL", "M-Pesa Paybill"
        TILL = "TILL", "M-Pesa Till Number"
        POCHI = "POCHI", "M-Pesa Pochi la Biashara"
        SEND_MONEY = "SEND_MONEY", "M-Pesa Send Money"

    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.CUSTOMER
    )
    phone = models.CharField(max_length=20, blank=True)
    preferred_location = models.CharField(max_length=120, blank=True)
    budget = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    email_verified = models.BooleanField(default=False)
    is_document_verified = models.BooleanField(default=False)

    payment_method = models.CharField(
        max_length=20, choices=PaymentMethod.choices, blank=True
    )
    payment_number = models.CharField(
        max_length=30, blank=True,
        help_text="Paybill / Till / Pochi number (or phone for Send Money)",
    )
    payment_account_number = models.CharField(
        max_length=30, blank=True,
        help_text="Account number (only used when payment_method is PAYBILL)",
    )
    payment_account_name = models.CharField(
        max_length=120, blank=True,
        help_text="Name registered on the payment method",
    )

    uses_agent = models.BooleanField(default=False)
    agent_name = models.CharField(max_length=120, blank=True)
    agent_phone = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return self.username

    def is_owner(self):
        return self.role == self.Role.OWNER

    def current_subscription(self):
        now = timezone.now()
        return (
            self.subscriptions.filter(is_active=True, end_date__gte=now)
            .order_by("-end_date")
            .first()
        )

    def has_active_subscription(self):
        return self.current_subscription() is not None

    def listing_limit(self):
        sub = self.current_subscription()
        if sub and sub.plan:
            return sub.plan.max_listings
        return 1

    def verified_properties(self):
        return self.property_docs.filter(is_verified=True)


class EmailOTP(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="email_otps"
    )
    code = models.CharField(max_length=6)
    is_used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    @classmethod
    def generate_for_user(cls, user):
        cls.objects.filter(user=user, is_used=False).update(is_used=True)
        code = f"{random.randint(0, 999999):06d}"
        expires_at = timezone.now() + timezone.timedelta(minutes=15)
        return cls.objects.create(user=user, code=code, expires_at=expires_at)

    def is_expired(self):
        return timezone.now() >= self.expires_at

    def __str__(self):
        return f"{self.user.username} - {self.code}"


class OwnerVerification(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Review"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="owner_verification",
    )
    national_id = models.CharField(max_length=30)
    chief_phone = models.CharField(max_length=20)
    id_card_document = models.FileField(
        upload_to="owner_verifications/id_cards/", blank=True, null=True
    )
    terms_accepted = models.BooleanField(default=False)
    signed_full_name = models.CharField(max_length=200, blank=True)
    terms_signed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.PENDING
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    property_address = models.CharField(max_length=200, blank=True)
    title_deed_document = models.FileField(
        upload_to="owner_verifications/title_deeds/", blank=True, null=True
    )
    house_document = models.FileField(
        upload_to="owner_verifications/house_docs/", blank=True, null=True
    )

    def __str__(self):
        return f"{self.user.username} - {self.get_status_display()}"


class OwnerPropertyDoc(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Review"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="property_docs",
    )
    property_label = models.CharField(max_length=120)
    property_address = models.CharField(max_length=200)
    title_deed_number = models.CharField(max_length=80)
    title_deed_document = models.FileField(
        upload_to="owner_verifications/title_deeds/"
    )
    house_document = models.FileField(upload_to="owner_verifications/house_docs/")
    status = models.CharField(
        max_length=15, choices=Status.choices, default=Status.PENDING
    )
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "title_deed_number"],
                name="unique_title_deed_per_owner",
            )
        ]

    def __str__(self):
        return f"{self.property_label} — {self.title_deed_number}"
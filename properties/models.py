from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.text import slugify


AMENITY_CHOICES = [
    ("WATER", "Water"),
    ("ELECTRICITY", "Electricity"),
    ("WIFI", "WiFi"),
    ("PARKING", "Parking"),
    ("SECURITY", "24/7 Security"),
    ("CCTV", "CCTV"),
    ("GATED", "Gated Compound"),
    ("BOREHOLE", "Borehole"),
    ("SOLAR", "Solar Water Heater"),
    ("FURNISHED", "Furnished"),
    ("AIRCON", "Air Conditioning"),
    ("BALCONY", "Balcony"),
    ("KITCHEN_CABINETS", "Kitchen Cabinets"),
    ("WARDROBE", "Built-in Wardrobe"),
    ("TILED_FLOORS", "Tiled Floors"),
    ("HOT_SHOWER", "Hot Shower"),
    ("GARBAGE", "Garbage Collection"),
    ("PET_FRIENDLY", "Pet Friendly"),
]


class Property(models.Model):
    class PropertyType(models.TextChoices):
        SINGLE_ROOM = "SINGLE_ROOM", "Single Room"
        BEDSITTER = "BEDSITTER", "Bedsitter"
        ONE_BEDROOM = "ONE_BEDROOM", "1 Bedroom"
        TWO_BEDROOM = "TWO_BEDROOM", "2 Bedroom"
        THREE_BEDROOM = "THREE_BEDROOM", "3+ Bedroom"
        APARTMENT = "APARTMENT", "Apartment"
        HOUSE = "HOUSE", "House / Bungalow"

    class Availability(models.TextChoices):
        VACANT = "VACANT", "Vacant"
        OCCUPIED = "OCCUPIED", "Occupied"

    class ModerationStatus(models.TextChoices):
        PENDING = "PENDING", "Pending Review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        FLAGGED = "FLAGGED", "Flagged"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="properties",
    )
    property_doc = models.ForeignKey(
        "accounts.OwnerPropertyDoc",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="listings",
    )
    title_deed_number = models.CharField(
        max_length=80,
        blank=True,
        help_text="Auto-copied from the verified property document",
    )
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=230, unique=True, blank=True)
    description = models.TextField()
    property_type = models.CharField(
        max_length=20,
        choices=PropertyType.choices,
        default=PropertyType.BEDSITTER,
    )
    county = models.CharField(max_length=80)
    town_area = models.CharField(max_length=120)
    rent_kes = models.DecimalField(max_digits=12, decimal_places=2)
    deposit_kes = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    bedrooms = models.PositiveIntegerField(default=0)
    bathrooms = models.PositiveIntegerField(default=1)
    amenities = models.TextField(blank=True)

    availability = models.CharField(
        max_length=20, choices=Availability.choices, default=Availability.VACANT
    )
    moderation_status = models.CharField(
        max_length=20, choices=ModerationStatus.choices, default=ModerationStatus.PENDING
    )
    is_featured = models.BooleanField(default=False)
    is_locked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_featured", "-created_at"]
        verbose_name_plural = "Properties"

    def save(self, *args, **kwargs):
        # Auto-fill the title deed number from the linked verified doc
        if self.property_doc and not self.title_deed_number:
            self.title_deed_number = self.property_doc.title_deed_number
        if not self.slug:
            base_slug = slugify(self.title) or "property"
            slug = base_slug
            counter = 1
            while Property.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def amenity_codes(self):
        return [a.strip() for a in (self.amenities or "").split(",") if a.strip()]

    def amenity_labels(self):
        lookup = dict(AMENITY_CHOICES)
        return [lookup.get(code, code) for code in self.amenity_codes()]

    def __str__(self):
        return f"{self.title} - {self.town_area}, {self.county}"


class PropertyImage(models.Model):
    property = models.ForeignKey(
        Property, on_delete=models.CASCADE, related_name="images"
    )
    image = models.ImageField(upload_to="properties/%Y/%m/")
    is_primary = models.BooleanField(default=False)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_primary", "uploaded_at"]

    def __str__(self):
        return f"Image for {self.property.title}"


class SavedProperty(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_properties",
    )
    property = models.ForeignKey(
        Property, on_delete=models.CASCADE, related_name="saved_by"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "property")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user.username} saved {self.property.title}"


class Review(models.Model):
    property = models.ForeignKey(
        Property, on_delete=models.CASCADE, related_name="reviews"
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="property_reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("property", "customer")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.rating}/5 on {self.property.title} by {self.customer.username}"
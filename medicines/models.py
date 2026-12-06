
from django.db import models
from django.db.models import Q
from django.core.validators import MinValueValidator, MaxValueValidator


class MedicineCategory(models.Model):
    retailer = models.ForeignKey(
        "retailers.Retailer",
        on_delete=models.CASCADE,
        related_name="medicine_categories",
    )

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, default="")

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["retailer", "name"],
                name="unique_category_per_retailer",
            )
        ]
        ordering = ["name"]

    def __str__(self):
        return self.name


class Manufacturer(models.Model):
    retailer = models.ForeignKey(
        "retailers.Retailer",
        on_delete=models.CASCADE,
        related_name="manufacturers",
    )

    name = models.CharField(max_length=150)
    contact_person = models.CharField(max_length=100, blank=True, default="")
    phone = models.CharField(max_length=15, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["retailer", "name"],
                name="unique_manufacturer_per_retailer",
            )
        ]
        ordering = ["name"]

    def __str__(self):
        return self.name


class Unit(models.TextChoices):
    PCS = "PCS", "Piece"
    STRIP = "STRIP", "Strip"
    BOX = "BOX", "Box"
    BOTTLE = "BOTTLE", "Bottle"
    VIAL = "VIAL", "Vial"
    AMPOULE = "AMPOULE", "Ampoule"
    TUBE = "TUBE", "Tube"
    SACHET = "SACHET", "Sachet"
    PACK = "PACK", "Pack"
    MG = "MG", "Milligram"
    G = "G", "Gram"
    KG = "KG", "Kilogram"
    ML = "ML", "Millilitre"
    L = "L", "Litre"


class Medicine(models.Model):

    class DosageForm(models.TextChoices):
        TABLET = "TABLET", "Tablet"
        CAPSULE = "CAPSULE", "Capsule"
        SYRUP = "SYRUP", "Syrup"
        INJECTION = "INJECTION", "Injection"
        CREAM = "CREAM", "Cream"
        OINTMENT = "OINTMENT", "Ointment"
        DROPS = "DROPS", "Drops"
        POWDER = "POWDER", "Powder"
        OTHER = "OTHER", "Other"

    retailer = models.ForeignKey(
        "retailers.Retailer",
        on_delete=models.CASCADE,
        related_name="medicines",
    )

    name = models.CharField(max_length=200)
    generic_name = models.CharField(max_length=200, blank=True, default="")

    category = models.ForeignKey(
        MedicineCategory,
        on_delete=models.PROTECT,
        related_name="medicines",
    )

    manufacturer = models.ForeignKey(
        Manufacturer,
        on_delete=models.PROTECT,
        related_name="medicines",
        null=True,
        blank=True,
    )

    unit = models.CharField(
        max_length=20,
        choices=Unit.choices,
    )

    

    composition = models.TextField(blank=True, default="")
    strength = models.CharField(max_length=100, blank=True, default="")

    dosage_form = models.CharField(
        max_length=20,
        choices=DosageForm.choices,
        default=DosageForm.OTHER,
    )

    barcode = models.CharField(max_length=100, blank=True, default="")
    hsn_code = models.CharField(max_length=20, blank=True, default="")

    gst_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(100),
        ],
    )

    description = models.TextField(blank=True, default="")

    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["retailer", "barcode"],
                condition=~Q(barcode=""),
                name="unique_medicine_barcode_per_retailer",
            )
        ]
        ordering = ["name"]

    def __str__(self):
        return self.name

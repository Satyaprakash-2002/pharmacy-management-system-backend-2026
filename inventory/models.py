from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q, F
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.utils import timezone

from medicines.models import Unit


# -----------------------------------------------------------#
# Quantity Validation
# -----------------------------------------------------------#

# Units that do not allow fractional quantities.
COUNT_BASED_UNITS = {
    Unit.PCS,
    Unit.STRIP,
    Unit.BOX,
    Unit.BOTTLE,
    Unit.VIAL,
    Unit.AMPOULE,
    Unit.TUBE,
    Unit.SACHET,
    Unit.PACK,
}


def validate_quantity_for_unit(quantity, unit):
    """
    Count-based units must contain whole numbers.
    Weight-based and volume-based units can contain decimals.
    """

    if quantity is None:
        return

    if unit in COUNT_BASED_UNITS:
        if quantity != int(quantity):
            raise ValidationError(
                f"Fractional quantities are not allowed for {unit}."
            )


# -----------------------------------------------------------#
# Medicine Batch
# -----------------------------------------------------------#

class MedicineBatch(models.Model):

    # Medicine associated with this manufacturing batch.
    medicine = models.ForeignKey(
        "medicines.Medicine",
        on_delete=models.PROTECT,
        related_name="batches",
    )

    # Original batch number provided by the manufacturer.
    batch_number = models.CharField(max_length=100)

    # Manufacturing date of the medicine batch.
    manufacturing_date = models.DateField()

    # Expiry date of the medicine batch.
    expiry_date = models.DateField()

    # Indicates whether the batch is currently active.
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["medicine", "batch_number"],
                name="unique_batch_per_medicine",
            ),

            models.CheckConstraint(
                condition=Q(
                    expiry_date__gt=F("manufacturing_date")
                ),
                name="batch_expiry_after_manufacturing",
            ),
        ]

        indexes = [
            models.Index(fields=["expiry_date"]),
            models.Index(fields=["batch_number"]),
            models.Index(fields=["is_active", "expiry_date"]),
        ]

        ordering = ["expiry_date", "batch_number"]

        verbose_name = "Medicine Batch"
        verbose_name_plural = "Medicine Batches"

    def clean(self):
        super().clean()

        errors = {}

        # Validate batch number.
        if not self.batch_number or not self.batch_number.strip():
            errors["batch_number"] = "Batch number is required."

        # Manufacturing date cannot be in the future.
        if self.manufacturing_date:
            if self.manufacturing_date > timezone.localdate():
                errors["manufacturing_date"] = (
                    "Manufacturing date cannot be in the future."
                )

        # Expiry date must be after manufacturing date.
        if self.manufacturing_date and self.expiry_date:
            if self.expiry_date <= self.manufacturing_date:
                errors["expiry_date"] = (
                    "Expiry date must be after manufacturing date."
                )

        if errors:
            raise ValidationError(errors)

    @property
    def is_expired(self):
        return self.expiry_date < timezone.localdate()

    @property
    def days_until_expiry(self):
        return (
            self.expiry_date - timezone.localdate()
        ).days

    def __str__(self):
        return f"{self.medicine.name} - {self.batch_number}"


# -----------------------------------------------------------#
# Inventory Stock
# -----------------------------------------------------------#

class InventoryStock(models.Model):

    # Branch where the medicine stock is available.
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        related_name="inventory_stocks",
    )

    # Manufacturing batch associated with the stock.
    batch = models.ForeignKey(
        MedicineBatch,
        on_delete=models.PROTECT,
        related_name="inventory_stocks",
    )

    # Current physical stock quantity.
    quantity = models.DecimalField(
        max_digits=15,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[
            MinValueValidator(Decimal("0.000")),
        ],
    )

    # Current weighted average purchase cost per inventory unit.
    purchase_price = models.DecimalField(
        max_digits=16,
        decimal_places=6,
        validators=[
            MinValueValidator(Decimal("0.000000")),
        ],
        help_text="Current weighted average purchase cost per unit.",
    )

    # Selling price per inventory unit.
    selling_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.00")),
        ],
    )

    # Maximum retail price per inventory unit.
    mrp = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.00")),
        ],
    )

    # Indicates whether the inventory record is active.
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "batch"],
                name="unique_inventory_branch_batch",
            ),

            models.CheckConstraint(
                condition=Q(quantity__gte=0),
                name="inventory_quantity_non_negative",
            ),

            models.CheckConstraint(
                condition=Q(purchase_price__gte=0),
                name="inventory_purchase_price_non_negative",
            ),

            models.CheckConstraint(
                condition=Q(selling_price__gte=0),
                name="inventory_selling_price_non_negative",
            ),

            models.CheckConstraint(
                condition=Q(mrp__gte=0),
                name="inventory_mrp_non_negative",
            ),

            models.CheckConstraint(
                condition=Q(selling_price__lte=F("mrp")),
                name="inventory_selling_price_within_mrp",
            ),
        ]

        indexes = [
            models.Index(fields=["branch", "is_active"]),
            models.Index(fields=["branch", "quantity"]),
        ]

        ordering = ["-created_at"]

        verbose_name = "Inventory Stock"
        verbose_name_plural = "Inventory Stocks"

    def clean(self):
        super().clean()

        errors = {}

        # Medicine and branch must belong to the same retailer.
        if self.branch_id and self.batch_id:
            if (
                self.branch.retailer_id
                != self.batch.medicine.retailer_id
            ):
                errors["batch"] = (
                    "Medicine and branch must belong "
                    "to the same retailer."
                )

        # Validate quantity according to medicine unit.
        if self.batch_id and self.quantity is not None:
            try:
                validate_quantity_for_unit(
                    self.quantity,
                    self.batch.medicine.unit,
                )
            except ValidationError as error:
                errors["quantity"] = error.messages

        # Selling price cannot exceed MRP.
        if self.selling_price is not None and self.mrp is not None:
            if self.selling_price > self.mrp:
                errors["selling_price"] = (
                    "Selling price cannot exceed MRP."
                )

        if errors:
            raise ValidationError(errors)

    @property
    def medicine(self):
        return self.batch.medicine

    @property
    def retailer(self):
        return self.branch.retailer

    @property
    def unit(self):
        return self.batch.medicine.unit

    @property
    def is_saleable(self):
        return (
            self.is_active
            and self.branch.is_active
            and self.batch.is_active
            and self.batch.medicine.is_active
            and not self.batch.is_expired
            and self.quantity > 0
        )

    @property
    def usable_quantity(self):
        if self.is_saleable:
            return self.quantity

        return Decimal("0.000")

    @property
    def stock_value(self):
        return self.quantity * self.purchase_price

    def __str__(self):
        return (
            f"{self.branch.name} - "
            f"{self.batch.medicine.name} - "
            f"{self.batch.batch_number}"
        )


# -----------------------------------------------------------#
# Stock Movement
# -----------------------------------------------------------#

class StockMovement(models.Model):

    # Available stock movement types.
    class MovementType(models.TextChoices):
        OPENING_STOCK = "OPENING_STOCK", "Opening Stock"
        STOCK_IN = "STOCK_IN", "Stock In"
        STOCK_OUT = "STOCK_OUT", "Stock Out"
        ADJUSTMENT_IN = "ADJUSTMENT_IN", "Adjustment In"
        ADJUSTMENT_OUT = "ADJUSTMENT_OUT", "Adjustment Out"
        DAMAGED = "DAMAGED", "Damaged Stock"
        EXPIRED = "EXPIRED", "Expired Stock"

    # Inventory record affected by this movement.
    inventory_stock = models.ForeignKey(
        InventoryStock,
        on_delete=models.PROTECT,
        related_name="movements",
    )

    # Type of stock operation.
    movement_type = models.CharField(
        max_length=30,
        choices=MovementType.choices,
    )

    # Quantity added or deducted.
    quantity = models.DecimalField(
        max_digits=15,
        decimal_places=3,
        validators=[
            MinValueValidator(Decimal("0.001")),
        ],
    )

    # Stock quantity before the operation.
    previous_quantity = models.DecimalField(
        max_digits=15,
        decimal_places=3,
        validators=[
            MinValueValidator(Decimal("0.000")),
        ],
    )

    # Stock quantity after the operation.
    new_quantity = models.DecimalField(
        max_digits=15,
        decimal_places=3,
        validators=[
            MinValueValidator(Decimal("0.000")),
        ],
    )

    # Original purchase price per inventory unit.
    actual_purchase_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.00")),
        ],
        help_text="Original purchase price per unit for incoming purchases.",
    )

    # Cost per inventory unit applied to this stock movement.
    unit_cost = models.DecimalField(
        max_digits=16,
        decimal_places=6,
        validators=[
            MinValueValidator(Decimal("0.000000")),
        ],
        help_text="Cost per unit applied to this stock movement.",
    )

    # Weighted average purchase cost before the operation.
    previous_average_purchase_price = models.DecimalField(
        max_digits=16,
        decimal_places=6,
        validators=[
            MinValueValidator(Decimal("0.000000")),
        ],
        help_text="Weighted average purchase cost before the movement.",
    )

    # Weighted average purchase cost after the operation.
    new_average_purchase_price = models.DecimalField(
        max_digits=16,
        decimal_places=6,
        validators=[
            MinValueValidator(Decimal("0.000000")),
        ],
        help_text="Weighted average purchase cost after the movement.",
    )

    # User who performed the stock operation.
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )

    # Reason or additional information.
    remarks = models.TextField(
        blank=True,
        default="",
    )

    # Date and time of the stock operation.
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="movement_quantity_positive",
            ),

            models.CheckConstraint(
                condition=Q(previous_quantity__gte=0),
                name="movement_previous_quantity_non_negative",
            ),

            models.CheckConstraint(
                condition=Q(new_quantity__gte=0),
                name="movement_new_quantity_non_negative",
            ),

            # Actual purchase price must be null or non-negative.
            models.CheckConstraint(
                condition=(
                    Q(actual_purchase_price__isnull=True)
                    | Q(actual_purchase_price__gte=0)
                ),
                name="movement_actual_purchase_price_non_negative",
            ),

            # Unit cost cannot be negative.
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0),
                name="movement_unit_cost_non_negative",
            ),

            # Previous average purchase price cannot be negative.
            models.CheckConstraint(
                condition=Q(previous_average_purchase_price__gte=0),
                name="movement_previous_avg_price_non_negative",
            ),

            # New average purchase price cannot be negative.
            models.CheckConstraint(
                condition=Q(new_average_purchase_price__gte=0),
                name="movement_new_avg_price_non_negative",
            ),

            # Validate stock movement calculations.
            models.CheckConstraint(
                condition=(
                    Q(
                        movement_type__in=[
                            "OPENING_STOCK",
                            "STOCK_IN",
                            "ADJUSTMENT_IN",
                        ],
                        new_quantity=(
                            F("previous_quantity") + F("quantity")
                        ),
                    )
                    |
                    Q(
                        movement_type__in=[
                            "STOCK_OUT",
                            "ADJUSTMENT_OUT",
                            "DAMAGED",
                            "EXPIRED",
                        ],
                        new_quantity=(
                            F("previous_quantity") - F("quantity")
                        ),
                    )
                ),
                name="movement_quantity_calculation_valid",
            ),

            # Opening stock must start from zero.
            models.CheckConstraint(
                condition=(
                    ~Q(movement_type="OPENING_STOCK")
                    | Q(previous_quantity=0)
                ),
                name="opening_stock_previous_quantity_zero",
            ),

            # Allow only one opening stock movement per inventory.
            models.UniqueConstraint(
                fields=["inventory_stock"],
                condition=Q(movement_type="OPENING_STOCK"),
                name="unique_opening_stock_movement",
            ),
        ]

        indexes = [
            models.Index(
                fields=["inventory_stock", "created_at"]
            ),
            models.Index(
                fields=["movement_type", "created_at"]
            ),
        ]

        ordering = ["-created_at", "-id"]

        verbose_name = "Stock Movement"
        verbose_name_plural = "Stock Movements"

    def clean(self):
        super().clean()

        errors = {}

        # Validate quantity according to medicine unit.
        if self.inventory_stock_id:

            unit = self.inventory_stock.batch.medicine.unit

            for field_name in [
                "quantity",
                "previous_quantity",
                "new_quantity",
            ]:
                try:
                    validate_quantity_for_unit(
                        getattr(self, field_name),
                        unit,
                    )
                except ValidationError as error:
                    errors[field_name] = error.messages

        # Remarks are required for stock corrections and removals.
        if self.movement_type in [
            self.MovementType.ADJUSTMENT_IN,
            self.MovementType.ADJUSTMENT_OUT,
            self.MovementType.DAMAGED,
            self.MovementType.EXPIRED,
        ]:
            if not self.remarks or not self.remarks.strip():
                errors["remarks"] = (
                    "Remarks are required for this stock operation."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.inventory_stock.batch.medicine.name} - "
            f"{self.movement_type} - "
            f"{self.quantity}"
        )

# -----------------------------------------------------------#
# Stock Level Setting
# -----------------------------------------------------------#

class StockLevelSetting(models.Model):

    # Branch for which the minimum stock is configured.
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.CASCADE,
        related_name="stock_level_settings",
    )

    # Medicine for which the minimum stock is configured.
    medicine = models.ForeignKey(
        "medicines.Medicine",
        on_delete=models.CASCADE,
        related_name="stock_level_settings",
    )

    # Minimum required stock quantity.
    minimum_stock_level = models.DecimalField(
        max_digits=15,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[
            MinValueValidator(Decimal("0.000")),
        ],
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "medicine"],
                name="unique_stock_level_branch_medicine",
            ),

            models.CheckConstraint(
                condition=Q(minimum_stock_level__gte=0),
                name="minimum_stock_level_non_negative",
            ),
        ]

        ordering = ["medicine__name"]

        verbose_name = "Stock Level Setting"
        verbose_name_plural = "Stock Level Settings"

    def clean(self):
        super().clean()

        errors = {}

        # Medicine and branch must belong to the same retailer.
        if self.branch_id and self.medicine_id:
            if (
                self.branch.retailer_id
                != self.medicine.retailer_id
            ):
                errors["medicine"] = (
                    "Medicine and branch must belong "
                    "to the same retailer."
                )

        # Validate minimum stock according to medicine unit.
        if self.medicine_id:
            try:
                validate_quantity_for_unit(
                    self.minimum_stock_level,
                    self.medicine.unit,
                )
            except ValidationError as error:
                errors["minimum_stock_level"] = error.messages

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return (
            f"{self.branch.name} - "
            f"{self.medicine.name} - "
            f"Minimum: {self.minimum_stock_level}"
        )
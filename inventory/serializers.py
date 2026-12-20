# -----------------------------------------------------------#
# Imports
# -----------------------------------------------------------#

from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError as DjangoValidationError

from rest_framework import serializers

from accounts.models import User

from .models import (
    MedicineBatch,
    InventoryStock,
    StockMovement,
    StockLevelSetting,
    validate_quantity_for_unit,
)


# -----------------------------------------------------------#
# Common Validation Helpers
# -----------------------------------------------------------#

def get_request_user(serializer):
    request = serializer.context.get("request")

    if not request or not request.user.is_authenticated:
        raise serializers.ValidationError(
            "Authenticated user is required."
        )

    return request.user


def validate_retailer_access(serializer, retailer_id):

    user = get_request_user(serializer)

    if user.role == User.Role.PLATFORM_OWNER:
        raise serializers.ValidationError(
            "Platform Owner has read-only inventory access."
        )

    if not user.retailer_id:
        raise serializers.ValidationError(
            "User is not associated with any retailer."
        )

    if user.retailer_id != retailer_id:
        raise serializers.ValidationError(
            "You cannot access another retailer's records."
        )


def validate_branch_access(serializer, branch):

    validate_retailer_access(
        serializer,
        branch.retailer_id,
    )

    user = get_request_user(serializer)

    if user.role == User.Role.RETAILER_ADMIN:
        return

    if user.role == User.Role.BRANCH_ADMIN:

        if user.branch_id != branch.id:
            raise serializers.ValidationError(
                "You can only manage your assigned branch."
            )

        return

    raise serializers.ValidationError(
        "You do not have permission to manage inventory."
    )


def validate_unit_quantity(quantity, unit, field_name="quantity"):

    try:
        validate_quantity_for_unit(quantity, unit)

    except DjangoValidationError as error:

        raise serializers.ValidationError({
            field_name: error.messages,
        })


# -----------------------------------------------------------#
# Medicine Batch Serializer
# -----------------------------------------------------------#

class MedicineBatchSerializer(serializers.ModelSerializer):

    medicine_name = serializers.CharField(
        source="medicine.name",
        read_only=True,
    )

    retailer_id = serializers.IntegerField(
        source="medicine.retailer_id",
        read_only=True,
    )

    unit = serializers.CharField(
        source="medicine.unit",
        read_only=True,
    )

    is_expired = serializers.BooleanField(
        read_only=True,
    )

    days_until_expiry = serializers.IntegerField(
        read_only=True,
    )

    class Meta:
        model = MedicineBatch

        fields = [
            "id",
            "retailer_id",
            "medicine",
            "medicine_name",
            "unit",
            "batch_number",
            "manufacturing_date",
            "expiry_date",
            "is_expired",
            "days_until_expiry",
            "is_active",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "is_active",
            "created_at",
            "updated_at",
        ]

        # Duplicate validation is handled manually below.
        validators = []

    def validate_batch_number(self, value):

        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Batch number is required."
            )

        return value

    def validate(self, attrs):

        instance = self.instance
        user = get_request_user(self)

        medicine = attrs.get(
            "medicine",
            instance.medicine if instance else None,
        )

        batch_number = attrs.get(
            "batch_number",
            instance.batch_number if instance else None,
        )

        manufacturing_date = attrs.get(
            "manufacturing_date",
            instance.manufacturing_date if instance else None,
        )

        expiry_date = attrs.get(
            "expiry_date",
            instance.expiry_date if instance else None,
        )

        # Validate retailer ownership.
        validate_retailer_access(
            self,
            medicine.retailer_id,
        )

        # Only Retailer Admin and Branch Admin can create batches.
        if user.role not in [
            User.Role.RETAILER_ADMIN,
            User.Role.BRANCH_ADMIN,
        ]:
            raise serializers.ValidationError(
                "You do not have permission to manage batches."
            )

        # Only Retailer Admin can update shared batch details.
        if instance and user.role != User.Role.RETAILER_ADMIN:
            raise serializers.ValidationError(
                "Only Retailer Admin can update batch details."
            )

        # Prevent changing the associated medicine.
        if instance and medicine.id != instance.medicine_id:
            raise serializers.ValidationError({
                "medicine": "Associated medicine cannot be changed."
            })

        # Prevent creating batches for inactive medicines.
        if not instance and not medicine.is_active:
            raise serializers.ValidationError({
                "medicine": "Medicine is inactive."
            })

        # Manufacturing date validation.
        if manufacturing_date > timezone.localdate():
            raise serializers.ValidationError({
                "manufacturing_date": (
                    "Manufacturing date cannot be in the future."
                )
            })

        # Expiry date validation.
        if expiry_date <= manufacturing_date:
            raise serializers.ValidationError({
                "expiry_date": (
                    "Expiry date must be after manufacturing date."
                )
            })

        # Prevent modification of batch identity after stock history.
        if instance and instance.inventory_stocks.exists():

            if batch_number != instance.batch_number:
                raise serializers.ValidationError({
                    "batch_number": (
                        "Batch number cannot be changed after "
                        "inventory records have been created."
                    )
                })

            if manufacturing_date != instance.manufacturing_date:
                raise serializers.ValidationError({
                    "manufacturing_date": (
                        "Manufacturing date cannot be changed after "
                        "inventory records have been created."
                    )
                })

            if expiry_date != instance.expiry_date:
                raise serializers.ValidationError({
                    "expiry_date": (
                        "Expiry date cannot be changed after "
                        "inventory records have been created."
                    )
                })

        # Prevent duplicate batch numbers for the same medicine.
        queryset = MedicineBatch.objects.filter(
            medicine=medicine,
            batch_number__iexact=batch_number,
        )

        if instance:
            queryset = queryset.exclude(pk=instance.pk)

        if queryset.exists():
            raise serializers.ValidationError({
                "batch_number": (
                    "This batch number already exists for "
                    "the selected medicine."
                )
            })

        return attrs


# -----------------------------------------------------------#
# Inventory Stock Serializer
# -----------------------------------------------------------#

class InventoryStockSerializer(serializers.ModelSerializer):

    retailer_id = serializers.IntegerField(
        source="branch.retailer_id",
        read_only=True,
    )

    branch_name = serializers.CharField(
        source="branch.name",
        read_only=True,
    )

    medicine_id = serializers.IntegerField(
        source="batch.medicine_id",
        read_only=True,
    )

    medicine_name = serializers.CharField(
        source="batch.medicine.name",
        read_only=True,
    )

    batch_number = serializers.CharField(
        source="batch.batch_number",
        read_only=True,
    )

    manufacturing_date = serializers.DateField(
        source="batch.manufacturing_date",
        read_only=True,
    )

    expiry_date = serializers.DateField(
        source="batch.expiry_date",
        read_only=True,
    )

    unit = serializers.CharField(
        source="batch.medicine.unit",
        read_only=True,
    )

    is_expired = serializers.BooleanField(
        source="batch.is_expired",
        read_only=True,
    )

    is_saleable = serializers.BooleanField(
        read_only=True,
    )

    usable_quantity = serializers.DecimalField(
        max_digits=15,
        decimal_places=3,
        read_only=True,
    )

    stock_value = serializers.DecimalField(
        max_digits=24,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = InventoryStock

        fields = [
            "id",
            "retailer_id",
            "branch",
            "branch_name",
            "batch",
            "batch_number",
            "medicine_id",
            "medicine_name",
            "unit",
            "manufacturing_date",
            "expiry_date",
            "quantity",
            "usable_quantity",
            "purchase_price",
            "selling_price",
            "mrp",
            "stock_value",
            "is_expired",
            "is_saleable",
            "is_active",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "quantity",
            "is_active",
            "created_at",
            "updated_at",
        ]

        validators = []

    def validate(self, attrs):

        instance = self.instance

        branch = attrs.get(
            "branch",
            instance.branch if instance else None,
        )

        batch = attrs.get(
            "batch",
            instance.batch if instance else None,
        )

        purchase_price = attrs.get(
            "purchase_price",
            instance.purchase_price if instance else None,
        )

        selling_price = attrs.get(
            "selling_price",
            instance.selling_price if instance else None,
        )

        mrp = attrs.get(
            "mrp",
            instance.mrp if instance else None,
        )

        # Validate branch ownership and user access.
        validate_branch_access(self, branch)

        # Branch and medicine must belong to the same retailer.
        if branch.retailer_id != batch.medicine.retailer_id:
            raise serializers.ValidationError({
                "batch": (
                    "Branch and medicine must belong "
                    "to the same retailer."
                )
            })

        # Branch must be active.
        if not branch.is_active:
            raise serializers.ValidationError({
                "branch": "Branch is inactive."
            })

        # Medicine must be active.
        if not batch.medicine.is_active:
            raise serializers.ValidationError({
                "batch": "Associated medicine is inactive."
            })

        # Batch must be active.
        if not batch.is_active:
            raise serializers.ValidationError({
                "batch": "Medicine batch is inactive."
            })

        # Prevent normal inventory creation/update for expired batches.
        if batch.is_expired:
            raise serializers.ValidationError({
                "batch": "Medicine batch has expired."
            })

        if instance:

            # Prevent changing the inventory branch.
            if branch.id != instance.branch_id:
                raise serializers.ValidationError({
                    "branch": "Inventory branch cannot be changed."
                })

            # Prevent changing the inventory batch.
            if batch.id != instance.batch_id:
                raise serializers.ValidationError({
                    "batch": "Inventory batch cannot be changed."
                })

            # Inventory stock must be active.
            if not instance.is_active:
                raise serializers.ValidationError(
                    "Inventory stock is inactive."
                )

            # Purchase cost is managed through stock services.
            if purchase_price != instance.purchase_price:
                raise serializers.ValidationError({
                    "purchase_price": (
                        "Purchase price must be updated through "
                        "authorized stock operations."
                    )
                })

        # Prevent negative prices.
        if purchase_price < 0:
            raise serializers.ValidationError({
                "purchase_price": "Purchase price cannot be negative."
            })

        if selling_price < 0:
            raise serializers.ValidationError({
                "selling_price": "Selling price cannot be negative."
            })

        if mrp < 0:
            raise serializers.ValidationError({
                "mrp": "MRP cannot be negative."
            })

        # Selling price cannot exceed MRP.
        if selling_price > mrp:
            raise serializers.ValidationError({
                "selling_price": "Selling price cannot exceed MRP."
            })

        # Prevent direct quantity updates.
        if "quantity" in self.initial_data:
            raise serializers.ValidationError({
                "quantity": (
                    "Quantity must be managed through "
                    "dedicated stock operations."
                )
            })

        # Prevent duplicate branch and batch inventory records.
        queryset = InventoryStock.objects.filter(
            branch=branch,
            batch=batch,
        )

        if instance:
            queryset = queryset.exclude(pk=instance.pk)

        if queryset.exists():
            raise serializers.ValidationError({
                "batch": (
                    "Inventory already exists for this branch "
                    "and batch. Use the stock-in operation."
                )
            })

        return attrs

    # -------------------------------------------------------#
    # Update Inventory Prices Safely
    # -------------------------------------------------------#

    @transaction.atomic
    def update(self, instance, validated_data):

        # Lock and retrieve the latest inventory record.
        inventory_stock = (
            InventoryStock.objects
            .select_for_update()
            .get(pk=instance.pk)
        )

        # Revalidate using the latest inventory record.
        self.instance = inventory_stock

        validated_data = self.validate(validated_data)

        # Only selling price and MRP can be updated.
        allowed_fields = (
            "selling_price",
            "mrp",
        )

        updated_fields = []

        for field in allowed_fields:

            if field in validated_data:

                setattr(
                    inventory_stock,
                    field,
                    validated_data[field],
                )

                updated_fields.append(field)

        # Save only the updated fields.
        if updated_fields:

            updated_fields.append("updated_at")

            inventory_stock.save(
                update_fields=updated_fields,
            )

        return inventory_stock


# -----------------------------------------------------------#
# Common Stock Operation Serializer
# -----------------------------------------------------------#

class BaseStockOperationSerializer(serializers.Serializer):

    quantity = serializers.DecimalField(
        max_digits=15,
        decimal_places=3,
        min_value=Decimal("0.001"),
    )

    remarks = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=True,
    )

    def validate(self, attrs):

        inventory_stock = self.context.get("inventory_stock")

        if inventory_stock is None:
            raise serializers.ValidationError(
                "Inventory stock context is required."
            )

        # Validate branch access.
        validate_branch_access(
            self,
            inventory_stock.branch,
        )

        # Validate quantity based on medicine unit.
        validate_unit_quantity(
            attrs["quantity"],
            inventory_stock.batch.medicine.unit,
        )

        return attrs

    def validate_active_stock(self, inventory_stock):

        if not inventory_stock.branch.is_active:
            raise serializers.ValidationError(
                "Branch is inactive."
            )

        if not inventory_stock.batch.medicine.is_active:
            raise serializers.ValidationError(
                "Medicine is inactive."
            )

        if not inventory_stock.batch.is_active:
            raise serializers.ValidationError(
                "Medicine batch is inactive."
            )

        if not inventory_stock.is_active:
            raise serializers.ValidationError(
                "Inventory stock is inactive."
            )

        if inventory_stock.batch.is_expired:
            raise serializers.ValidationError(
                "Medicine batch has expired."
            )

    def validate_available_quantity(self, inventory_stock, quantity):

        if quantity > inventory_stock.quantity:
            raise serializers.ValidationError({
                "quantity": (
                    f"Insufficient stock. Available quantity: "
                    f"{inventory_stock.quantity}."
                )
            })


# -----------------------------------------------------------#
# Opening Stock Serializer
# -----------------------------------------------------------#

class OpeningStockSerializer(BaseStockOperationSerializer):

    def validate(self, attrs):

        attrs = super().validate(attrs)

        inventory_stock = self.context["inventory_stock"]

        self.validate_active_stock(inventory_stock)

        # Opening stock is only allowed before any stock movement.
        if (
            inventory_stock.quantity != 0
            or inventory_stock.movements.exists()
        ):
            raise serializers.ValidationError(
                "Opening stock can only be added before "
                "the first stock movement."
            )

        return attrs


# -----------------------------------------------------------#
# Stock In Serializer
# -----------------------------------------------------------#

class StockInSerializer(BaseStockOperationSerializer):

    purchase_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.00"),
    )

    def validate(self, attrs):

        attrs = super().validate(attrs)

        inventory_stock = self.context["inventory_stock"]

        self.validate_active_stock(inventory_stock)

        return attrs


# -----------------------------------------------------------#
# Stock Out Serializer
# -----------------------------------------------------------#

class StockOutSerializer(BaseStockOperationSerializer):

    def validate(self, attrs):

        attrs = super().validate(attrs)

        inventory_stock = self.context["inventory_stock"]

        self.validate_active_stock(inventory_stock)

        self.validate_available_quantity(
            inventory_stock,
            attrs["quantity"],
        )

        return attrs


# -----------------------------------------------------------#
# Stock Adjustment Serializer
# -----------------------------------------------------------#

class StockAdjustmentSerializer(BaseStockOperationSerializer):

    class AdjustmentType:

        IN = "ADJUSTMENT_IN"
        OUT = "ADJUSTMENT_OUT"

    adjustment_type = serializers.ChoiceField(
        choices=[
            (
                AdjustmentType.IN,
                "Adjustment In",
            ),
            (
                AdjustmentType.OUT,
                "Adjustment Out",
            ),
        ]
    )

    # Optional valuation cost for Adjustment In.
    unit_cost = serializers.DecimalField(
        max_digits=16,
        decimal_places=6,
        min_value=Decimal("0.000000"),
        required=False,
    )

    remarks = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
    )

    def validate(self, attrs):

        attrs = super().validate(attrs)

        inventory_stock = self.context["inventory_stock"]

        adjustment_type = attrs["adjustment_type"]

        if adjustment_type == self.AdjustmentType.IN:

            # Increasing stock requires active and valid inventory.
            self.validate_active_stock(inventory_stock)

        else:

            # Adjustment Out must use the existing average cost.
            if "unit_cost" in attrs:

                raise serializers.ValidationError({
                    "unit_cost": (
                        "Unit cost cannot be provided "
                        "for Adjustment Out."
                    )
                })

            # Allow authorized downward corrections even
            # for inactive or expired inventory.
            self.validate_available_quantity(
                inventory_stock,
                attrs["quantity"],
            )

        return attrs


# -----------------------------------------------------------#
# Damaged Stock Serializer
# -----------------------------------------------------------#

class DamagedStockSerializer(BaseStockOperationSerializer):

    remarks = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
    )

    def validate(self, attrs):

        attrs = super().validate(attrs)

        inventory_stock = self.context["inventory_stock"]

        self.validate_available_quantity(
            inventory_stock,
            attrs["quantity"],
        )

        return attrs


# -----------------------------------------------------------#
# Expired Stock Serializer
# -----------------------------------------------------------#

class ExpiredStockSerializer(BaseStockOperationSerializer):

    remarks = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
    )

    def validate(self, attrs):

        attrs = super().validate(attrs)

        inventory_stock = self.context["inventory_stock"]

        # Only expired batches can use this operation.
        if not inventory_stock.batch.is_expired:
            raise serializers.ValidationError(
                "This medicine batch has not expired."
            )

        self.validate_available_quantity(
            inventory_stock,
            attrs["quantity"],
        )

        return attrs


# -----------------------------------------------------------#
# Stock Movement Serializer
# -----------------------------------------------------------#

class StockMovementSerializer(serializers.ModelSerializer):

    retailer_id = serializers.IntegerField(
        source="inventory_stock.branch.retailer_id",
        read_only=True,
    )

    branch_id = serializers.IntegerField(
        source="inventory_stock.branch_id",
        read_only=True,
    )

    branch_name = serializers.CharField(
        source="inventory_stock.branch.name",
        read_only=True,
    )

    medicine_id = serializers.IntegerField(
        source="inventory_stock.batch.medicine_id",
        read_only=True,
    )

    medicine_name = serializers.CharField(
        source="inventory_stock.batch.medicine.name",
        read_only=True,
    )

    batch_number = serializers.CharField(
        source="inventory_stock.batch.batch_number",
        read_only=True,
    )

    unit = serializers.CharField(
        source="inventory_stock.batch.medicine.unit",
        read_only=True,
    )

    movement_type_display = serializers.CharField(
        source="get_movement_type_display",
        read_only=True,
    )

    performed_by_username = serializers.CharField(
        source="performed_by.username",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = StockMovement

        fields = [
            "id",
            "retailer_id",
            "inventory_stock",
            "branch_id",
            "branch_name",
            "medicine_id",
            "medicine_name",
            "batch_number",
            "unit",
            "movement_type",
            "movement_type_display",
            "quantity",
            "previous_quantity",
            "new_quantity",
            "actual_purchase_price",
            "unit_cost",
            "previous_average_purchase_price",
            "new_average_purchase_price",
            "performed_by",
            "performed_by_username",
            "remarks",
            "created_at",
        ]

        read_only_fields = fields

# -----------------------------------------------------------#
# Stock Level Setting Serializer
# -----------------------------------------------------------#

class StockLevelSettingSerializer(serializers.ModelSerializer):

    retailer_id = serializers.IntegerField(
        source="branch.retailer_id",
        read_only=True,
    )

    branch_name = serializers.CharField(
        source="branch.name",
        read_only=True,
    )

    medicine_name = serializers.CharField(
        source="medicine.name",
        read_only=True,
    )

    unit = serializers.CharField(
        source="medicine.unit",
        read_only=True,
    )

    class Meta:
        model = StockLevelSetting

        fields = [
            "id",
            "retailer_id",
            "branch",
            "branch_name",
            "medicine",
            "medicine_name",
            "unit",
            "minimum_stock_level",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]

        validators = []

    def validate(self, attrs):

        instance = self.instance

        branch = attrs.get(
            "branch",
            instance.branch if instance else None,
        )

        medicine = attrs.get(
            "medicine",
            instance.medicine if instance else None,
        )

        minimum_stock_level = attrs.get(
            "minimum_stock_level",
            instance.minimum_stock_level
            if instance else Decimal("0.000"),
        )

        # Validate branch access.
        validate_branch_access(self, branch)

        # Branch and medicine must belong to the same retailer.
        if branch.retailer_id != medicine.retailer_id:
            raise serializers.ValidationError({
                "medicine": (
                    "Branch and medicine must belong "
                    "to the same retailer."
                )
            })

        if not branch.is_active:
            raise serializers.ValidationError({
                "branch": "Branch is inactive."
            })

        if not medicine.is_active:
            raise serializers.ValidationError({
                "medicine": "Medicine is inactive."
            })

        if instance:

            if branch.id != instance.branch_id:
                raise serializers.ValidationError({
                    "branch": "Branch cannot be changed."
                })

            if medicine.id != instance.medicine_id:
                raise serializers.ValidationError({
                    "medicine": "Medicine cannot be changed."
                })

        # Validate minimum stock quantity.
        if minimum_stock_level < 0:
            raise serializers.ValidationError({
                "minimum_stock_level": (
                    "Minimum stock level cannot be negative."
                )
            })

        validate_unit_quantity(
            minimum_stock_level,
            medicine.unit,
            field_name="minimum_stock_level",
        )

        # Prevent duplicate minimum stock settings.
        queryset = StockLevelSetting.objects.filter(
            branch=branch,
            medicine=medicine,
        )

        if instance:
            queryset = queryset.exclude(pk=instance.pk)

        if queryset.exists():
            raise serializers.ValidationError({
                "medicine": (
                    "Minimum stock level is already configured "
                    "for this medicine in the selected branch."
                )
            })

        return attrs


# -----------------------------------------------------------#
# Inventory Status Serializer
# -----------------------------------------------------------#

class InventoryStatusSerializer(serializers.Serializer):

    is_active = serializers.BooleanField()
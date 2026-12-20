# -----------------------------------------------------------#
# Imports
# -----------------------------------------------------------#

from decimal import Decimal, ROUND_HALF_UP, localcontext

from django.db import transaction
from django.core.exceptions import ValidationError as DjangoValidationError

from rest_framework.exceptions import ValidationError, PermissionDenied

from accounts.models import User

from .models import (
    InventoryStock,
    StockMovement,
    validate_quantity_for_unit,
)


# -----------------------------------------------------------#
# Constants
# -----------------------------------------------------------#

ZERO_QUANTITY = Decimal("0.000")
ZERO_COST = Decimal("0.000000")

COST_PRECISION = Decimal("0.000001")

MovementType = StockMovement.MovementType


# -----------------------------------------------------------#
# Common Validation Helpers
# -----------------------------------------------------------#

def validate_model_field(model, field_name, value):

    try:

        field = model._meta.get_field(field_name)

        return field.clean(value, None)

    except DjangoValidationError as error:

        raise ValidationError({
            field_name: error.messages,
        })


def validate_inventory_access(inventory_stock, user):

    if not user or not user.is_authenticated or not user.is_active:

        raise PermissionDenied(
            "An active authenticated user is required."
        )

    if user.role == User.Role.PLATFORM_OWNER:

        raise PermissionDenied(
            "Platform Owner has read-only inventory access."
        )

    if user.retailer_id != inventory_stock.branch.retailer_id:

        raise PermissionDenied(
            "You cannot manage another retailer's inventory."
        )

    if (
        inventory_stock.branch.retailer_id
        != inventory_stock.batch.medicine.retailer_id
    ):

        raise ValidationError(
            "Branch and medicine must belong to the same retailer."
        )

    if user.role == User.Role.RETAILER_ADMIN:

        return

    if user.role == User.Role.BRANCH_ADMIN:

        if user.branch_id != inventory_stock.branch_id:

            raise PermissionDenied(
                "You can only manage your assigned branch."
            )

        return

    raise PermissionDenied(
        "You do not have permission to manage inventory."
    )


# -----------------------------------------------------------#
# Validate Active Inventory
# -----------------------------------------------------------#

def validate_active_stock(inventory_stock):

    if not inventory_stock.branch.is_active:

        raise ValidationError(
            "Branch is inactive."
        )

    if not inventory_stock.batch.medicine.is_active:

        raise ValidationError(
            "Medicine is inactive."
        )

    if not inventory_stock.batch.is_active:

        raise ValidationError(
            "Medicine batch is inactive."
        )

    if not inventory_stock.is_active:

        raise ValidationError(
            "Inventory stock is inactive."
        )

    if inventory_stock.batch.is_expired:

        raise ValidationError(
            "Medicine batch has expired."
        )


# -----------------------------------------------------------#
# Validate Stock Quantity
# -----------------------------------------------------------#

def validate_stock_quantity(inventory_stock, quantity):

    quantity = validate_model_field(
        StockMovement,
        "quantity",
        quantity,
    )

    if quantity <= ZERO_QUANTITY:

        raise ValidationError({
            "quantity": "Quantity must be greater than zero."
        })

    try:

        validate_quantity_for_unit(
            quantity,
            inventory_stock.batch.medicine.unit,
        )

    except DjangoValidationError as error:

        raise ValidationError({
            "quantity": error.messages,
        })

    return quantity


# -----------------------------------------------------------#
# Validate Available Quantity
# -----------------------------------------------------------#

def validate_available_quantity(inventory_stock, quantity):

    if quantity > inventory_stock.quantity:

        raise ValidationError({
            "quantity": (
                f"Insufficient stock. Available quantity: "
                f"{inventory_stock.quantity}."
            )
        })


# -----------------------------------------------------------#
# Validate Remarks
# -----------------------------------------------------------#

def validate_remarks(remarks, required=False):

    remarks = (remarks or "").strip()

    if required and not remarks:

        raise ValidationError({
            "remarks": "Remarks are required for this operation."
        })

    return remarks


# -----------------------------------------------------------#
# Lock Inventory Record
# -----------------------------------------------------------#

def get_locked_inventory_stock(inventory_stock_id, user):

    try:

        inventory_stock = (
            InventoryStock.objects
            .select_for_update()
            .get(pk=inventory_stock_id)
        )

    except InventoryStock.DoesNotExist:

        raise ValidationError({
            "inventory_stock": "Inventory stock does not exist."
        })

    validate_inventory_access(
        inventory_stock,
        user,
    )

    return inventory_stock


# -----------------------------------------------------------#
# Calculate Weighted Average Purchase Cost
# -----------------------------------------------------------#

def calculate_weighted_average(
    previous_quantity,
    previous_average_purchase_price,
    incoming_quantity,
    incoming_purchase_price,
):

    with localcontext() as context:

        context.prec = 40

        total_quantity = (
            previous_quantity + incoming_quantity
        )

        if incoming_quantity <= ZERO_QUANTITY:

            raise ValidationError({
                "quantity": "Incoming quantity must be positive."
            })

        if previous_quantity < ZERO_QUANTITY:

            raise ValidationError(
                "Previous stock quantity cannot be negative."
            )

        if (
            previous_average_purchase_price < ZERO_COST
            or incoming_purchase_price < ZERO_COST
        ):

            raise ValidationError(
                "Purchase cost cannot be negative."
            )

        previous_stock_value = (
            previous_quantity
            * previous_average_purchase_price
        )

        incoming_stock_value = (
            incoming_quantity
            * incoming_purchase_price
        )

        total_stock_value = (
            previous_stock_value
            + incoming_stock_value
        )

        average_purchase_price = (
            total_stock_value / total_quantity
        )

        return average_purchase_price.quantize(
            COST_PRECISION,
            rounding=ROUND_HALF_UP,
        )


# -----------------------------------------------------------#
# Check Reliable Purchase Cost
# -----------------------------------------------------------#

def has_reliable_purchase_cost(inventory_stock):

    return inventory_stock.movements.filter(
        movement_type__in=[
            MovementType.OPENING_STOCK,
            MovementType.STOCK_IN,
            MovementType.ADJUSTMENT_IN,
        ]
    ).exists()


# -----------------------------------------------------------#
# Create Stock Movement
# -----------------------------------------------------------#

def create_stock_movement(
    inventory_stock,
    movement_type,
    quantity,
    previous_quantity,
    new_quantity,
    unit_cost,
    previous_average_purchase_price,
    new_average_purchase_price,
    performed_by,
    actual_purchase_price=None,
    remarks="",
):

    movement = StockMovement(
        inventory_stock=inventory_stock,
        movement_type=movement_type,
        quantity=quantity,
        previous_quantity=previous_quantity,
        new_quantity=new_quantity,
        actual_purchase_price=actual_purchase_price,
        unit_cost=unit_cost,
        previous_average_purchase_price=(
            previous_average_purchase_price
        ),
        new_average_purchase_price=(
            new_average_purchase_price
        ),
        performed_by=performed_by,
        remarks=remarks,
    )

    try:

        movement.full_clean()

    except DjangoValidationError as error:

        raise ValidationError(error.message_dict)

    movement.save(force_insert=True)

    return movement


# -----------------------------------------------------------#
# Apply Stock Movement
# -----------------------------------------------------------#

def _apply_stock_movement(
    inventory_stock,
    movement_type,
    quantity,
    new_quantity,
    unit_cost,
    new_average_purchase_price,
    performed_by,
    actual_purchase_price=None,
    remarks="",
):

    previous_quantity = inventory_stock.quantity

    previous_average_purchase_price = (
        inventory_stock.purchase_price
    )

    # Validate the final quantity against model limits.
    new_quantity = validate_model_field(
        InventoryStock,
        "quantity",
        new_quantity,
    )

    # Validate the final weighted average purchase cost.
    new_average_purchase_price = validate_model_field(
        InventoryStock,
        "purchase_price",
        new_average_purchase_price,
    )

    # Update inventory quantity and average purchase cost.
    inventory_stock.quantity = new_quantity

    inventory_stock.purchase_price = (
        new_average_purchase_price
    )

    try:

        inventory_stock.full_clean()

    except DjangoValidationError as error:

        raise ValidationError(error.message_dict)

    # Save only stock-related fields.
    inventory_stock.save(
        update_fields=[
            "quantity",
            "purchase_price",
            "updated_at",
        ]
    )

    # Create the corresponding movement history.
    movement = create_stock_movement(
        inventory_stock=inventory_stock,
        movement_type=movement_type,
        quantity=quantity,
        previous_quantity=previous_quantity,
        new_quantity=new_quantity,
        actual_purchase_price=actual_purchase_price,
        unit_cost=unit_cost,
        previous_average_purchase_price=(
            previous_average_purchase_price
        ),
        new_average_purchase_price=(
            new_average_purchase_price
        ),
        performed_by=performed_by,
        remarks=remarks,
    )

    return inventory_stock, movement


# -----------------------------------------------------------#
# Opening Stock
# -----------------------------------------------------------#

@transaction.atomic
def add_opening_stock(
    inventory_stock_id,
    quantity,
    performed_by,
    remarks="",
):

    inventory_stock = get_locked_inventory_stock(
        inventory_stock_id,
        performed_by,
    )

    validate_active_stock(inventory_stock)

    quantity = validate_stock_quantity(
        inventory_stock,
        quantity,
    )

    remarks = validate_remarks(remarks)

    # Opening stock is allowed only before the first movement.
    if (
        inventory_stock.quantity != ZERO_QUANTITY
        or inventory_stock.movements.exists()
    ):

        raise ValidationError(
            "Opening stock can only be added before "
            "the first stock movement."
        )

    # Use the initial purchase cost from inventory creation.
    initial_purchase_price = (
        inventory_stock.purchase_price
    )

    return _apply_stock_movement(
        inventory_stock=inventory_stock,
        movement_type=MovementType.OPENING_STOCK,
        quantity=quantity,
        new_quantity=quantity,
        unit_cost=initial_purchase_price,
        new_average_purchase_price=initial_purchase_price,
        performed_by=performed_by,
        remarks=remarks,
    )


# -----------------------------------------------------------#
# Stock In
# -----------------------------------------------------------#

@transaction.atomic
def stock_in(
    inventory_stock_id,
    quantity,
    purchase_price,
    performed_by,
    remarks="",
):

    inventory_stock = get_locked_inventory_stock(
        inventory_stock_id,
        performed_by,
    )

    validate_active_stock(inventory_stock)

    quantity = validate_stock_quantity(
        inventory_stock,
        quantity,
    )

    purchase_price = validate_model_field(
        StockMovement,
        "actual_purchase_price",
        purchase_price,
    )

    if purchase_price is None:

        raise ValidationError({
            "purchase_price": "Purchase price is required."
        })

    remarks = validate_remarks(remarks)

    previous_quantity = inventory_stock.quantity

    previous_average_purchase_price = (
        inventory_stock.purchase_price
    )

    new_quantity = previous_quantity + quantity

    # Recalculate the moving weighted average.
    new_average_purchase_price = calculate_weighted_average(
        previous_quantity=previous_quantity,
        previous_average_purchase_price=(
            previous_average_purchase_price
        ),
        incoming_quantity=quantity,
        incoming_purchase_price=purchase_price,
    )

    return _apply_stock_movement(
        inventory_stock=inventory_stock,
        movement_type=MovementType.STOCK_IN,
        quantity=quantity,
        new_quantity=new_quantity,
        actual_purchase_price=purchase_price,
        unit_cost=purchase_price,
        new_average_purchase_price=(
            new_average_purchase_price
        ),
        performed_by=performed_by,
        remarks=remarks,
    )


# -----------------------------------------------------------#
# Stock Out
# -----------------------------------------------------------#

@transaction.atomic
def stock_out(
    inventory_stock_id,
    quantity,
    performed_by,
    remarks="",
):

    inventory_stock = get_locked_inventory_stock(
        inventory_stock_id,
        performed_by,
    )

    validate_active_stock(inventory_stock)

    quantity = validate_stock_quantity(
        inventory_stock,
        quantity,
    )

    validate_available_quantity(
        inventory_stock,
        quantity,
    )

    remarks = validate_remarks(remarks)

    new_quantity = (
        inventory_stock.quantity - quantity
    )

    current_average_purchase_price = (
        inventory_stock.purchase_price
    )

    return _apply_stock_movement(
        inventory_stock=inventory_stock,
        movement_type=MovementType.STOCK_OUT,
        quantity=quantity,
        new_quantity=new_quantity,
        unit_cost=current_average_purchase_price,
        new_average_purchase_price=(
            current_average_purchase_price
        ),
        performed_by=performed_by,
        remarks=remarks,
    )


# -----------------------------------------------------------#
# Stock Adjustment
# -----------------------------------------------------------#

@transaction.atomic
def adjust_stock(
    inventory_stock_id,
    adjustment_type,
    quantity,
    performed_by,
    remarks,
    unit_cost=None,
):

    inventory_stock = get_locked_inventory_stock(
        inventory_stock_id,
        performed_by,
    )

    quantity = validate_stock_quantity(
        inventory_stock,
        quantity,
    )

    remarks = validate_remarks(
        remarks,
        required=True,
    )

    previous_quantity = inventory_stock.quantity

    current_average_purchase_price = (
        inventory_stock.purchase_price
    )

    # -------------------------------------------------------#
    # Adjustment In
    # -------------------------------------------------------#

    if adjustment_type == MovementType.ADJUSTMENT_IN:

        validate_active_stock(inventory_stock)

        reliable_cost_available = (
            has_reliable_purchase_cost(inventory_stock)
        )

        if reliable_cost_available:

            # Use the existing reliable average purchase cost.
            adjustment_unit_cost = (
                current_average_purchase_price
            )

            # Prevent overriding an established purchase cost.
            if unit_cost is not None:

                unit_cost = validate_model_field(
                    StockMovement,
                    "unit_cost",
                    unit_cost,
                )

                if unit_cost != current_average_purchase_price:

                    raise ValidationError({
                        "unit_cost": (
                            "A reliable average purchase cost "
                            "already exists. Manual cost "
                            "override is not allowed."
                        )
                    })

        else:

            # Positive stock without valued movement history
            # indicates inconsistent inventory data.
            if previous_quantity > ZERO_QUANTITY:

                raise ValidationError(
                    "Existing stock has no reliable cost history. "
                    "Inventory records must be reviewed."
                )

            # Require verified cost when no reliable cost exists.
            if unit_cost is None:

                raise ValidationError({
                    "unit_cost": (
                        "A verified unit cost is required "
                        "because no reliable purchase cost "
                        "is available."
                    )
                })

            adjustment_unit_cost = validate_model_field(
                StockMovement,
                "unit_cost",
                unit_cost,
            )

        new_quantity = previous_quantity + quantity

        new_average_purchase_price = (
            calculate_weighted_average(
                previous_quantity=previous_quantity,
                previous_average_purchase_price=(
                    current_average_purchase_price
                ),
                incoming_quantity=quantity,
                incoming_purchase_price=adjustment_unit_cost,
            )
        )

        return _apply_stock_movement(
            inventory_stock=inventory_stock,
            movement_type=MovementType.ADJUSTMENT_IN,
            quantity=quantity,
            new_quantity=new_quantity,
            unit_cost=adjustment_unit_cost,
            new_average_purchase_price=(
                new_average_purchase_price
            ),
            performed_by=performed_by,
            remarks=remarks,
        )

    # -------------------------------------------------------#
    # Adjustment Out
    # -------------------------------------------------------#

    elif adjustment_type == MovementType.ADJUSTMENT_OUT:

        if unit_cost is not None:

            raise ValidationError({
                "unit_cost": (
                    "Unit cost cannot be provided "
                    "for Adjustment Out."
                )
            })

        validate_available_quantity(
            inventory_stock,
            quantity,
        )

        new_quantity = previous_quantity - quantity

        return _apply_stock_movement(
            inventory_stock=inventory_stock,
            movement_type=MovementType.ADJUSTMENT_OUT,
            quantity=quantity,
            new_quantity=new_quantity,
            unit_cost=current_average_purchase_price,
            new_average_purchase_price=(
                current_average_purchase_price
            ),
            performed_by=performed_by,
            remarks=remarks,
        )

    raise ValidationError({
        "adjustment_type": "Invalid stock adjustment type."
    })


# -----------------------------------------------------------#
# Remove Damaged Stock
# -----------------------------------------------------------#

@transaction.atomic
def remove_damaged_stock(
    inventory_stock_id,
    quantity,
    performed_by,
    remarks,
):

    inventory_stock = get_locked_inventory_stock(
        inventory_stock_id,
        performed_by,
    )

    quantity = validate_stock_quantity(
        inventory_stock,
        quantity,
    )

    validate_available_quantity(
        inventory_stock,
        quantity,
    )

    remarks = validate_remarks(
        remarks,
        required=True,
    )

    new_quantity = (
        inventory_stock.quantity - quantity
    )

    current_average_purchase_price = (
        inventory_stock.purchase_price
    )

    return _apply_stock_movement(
        inventory_stock=inventory_stock,
        movement_type=MovementType.DAMAGED,
        quantity=quantity,
        new_quantity=new_quantity,
        unit_cost=current_average_purchase_price,
        new_average_purchase_price=(
            current_average_purchase_price
        ),
        performed_by=performed_by,
        remarks=remarks,
    )


# -----------------------------------------------------------#
# Remove Expired Stock
# -----------------------------------------------------------#

@transaction.atomic
def remove_expired_stock(
    inventory_stock_id,
    quantity,
    performed_by,
    remarks,
):

    inventory_stock = get_locked_inventory_stock(
        inventory_stock_id,
        performed_by,
    )

    # Only expired batches can use this operation.
    if not inventory_stock.batch.is_expired:

        raise ValidationError(
            "This medicine batch has not expired."
        )

    quantity = validate_stock_quantity(
        inventory_stock,
        quantity,
    )

    validate_available_quantity(
        inventory_stock,
        quantity,
    )

    remarks = validate_remarks(
        remarks,
        required=True,
    )

    new_quantity = (
        inventory_stock.quantity - quantity
    )

    current_average_purchase_price = (
        inventory_stock.purchase_price
    )

    return _apply_stock_movement(
        inventory_stock=inventory_stock,
        movement_type=MovementType.EXPIRED,
        quantity=quantity,
        new_quantity=new_quantity,
        unit_cost=current_average_purchase_price,
        new_average_purchase_price=(
            current_average_purchase_price
        ),
        performed_by=performed_by,
        remarks=remarks,
    )
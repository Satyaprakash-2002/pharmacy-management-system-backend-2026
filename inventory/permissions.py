# -----------------------------------------------------------#
# Imports
# -----------------------------------------------------------#

from django.utils import timezone

from rest_framework.permissions import (
    BasePermission,
    SAFE_METHODS,
)

from rest_framework.exceptions import PermissionDenied

from accounts.models import User
from subscriptions.models import Subscription

from .models import (
    MedicineBatch,
    InventoryStock,
    StockMovement,
    StockLevelSetting,
)


# -----------------------------------------------------------#
# Inventory Read Permission
# -----------------------------------------------------------#

class CanViewInventory(BasePermission):

    message = "You do not have permission to view inventory."

    def has_permission(self, request, view):

        user = request.user

        if not user.is_authenticated or not user.is_active:
            return False

        if request.method not in SAFE_METHODS:
            return False

        if user.role == User.Role.PLATFORM_OWNER:
            return True

        if not user.retailer_id:
            return False

        if user.role == User.Role.RETAILER_ADMIN:
            return True

        return (
            user.role in [
                User.Role.BRANCH_ADMIN,
                User.Role.PHARMACIST,
                User.Role.CASHIER,
                User.Role.STAFF,
            ]
            and user.branch_id is not None
        )


# -----------------------------------------------------------#
# Inventory Management Permission
# -----------------------------------------------------------#

class CanManageInventory(BasePermission):

    message = "You do not have permission to manage inventory."

    def has_permission(self, request, view):

        user = request.user

        if not user.is_authenticated or not user.is_active:
            return False

        if not user.retailer_id:
            return False

        if user.role == User.Role.RETAILER_ADMIN:
            return True

        if user.role == User.Role.BRANCH_ADMIN:
            return user.branch_id is not None

        return False


# -----------------------------------------------------------#
# Inventory Read or Manage Permission
# -----------------------------------------------------------#

class CanViewOrManageInventory(BasePermission):

    def has_permission(self, request, view):

        if request.method in SAFE_METHODS:

            return CanViewInventory().has_permission(
                request,
                view,
            )

        return CanManageInventory().has_permission(
            request,
            view,
        )


# -----------------------------------------------------------#
# Medicine Batch Management Permission
# -----------------------------------------------------------#

class CanManageMedicineBatch(BasePermission):

    message = "You do not have permission to manage medicine batches."

    def has_permission(self, request, view):

        if request.method in SAFE_METHODS:

            return CanViewInventory().has_permission(
                request,
                view,
            )

        if not CanManageInventory().has_permission(
            request,
            view,
        ):
            return False

        user = request.user

        # Retailer Admin can manage shared medicine batches.
        if user.role == User.Role.RETAILER_ADMIN:
            return True

        # Branch Admin can create batches but cannot modify
        # or delete shared medicine batch records.
        if user.role == User.Role.BRANCH_ADMIN:

            return request.method == "POST"

        return False


# -----------------------------------------------------------#
# Stock Movement History Permission
# -----------------------------------------------------------#

class CanViewStockMovement(BasePermission):

    message = "You do not have permission to view stock movements."

    def has_permission(self, request, view):

        user = request.user

        if not CanViewInventory().has_permission(
            request,
            view,
        ):
            return False

        return user.role in [
            User.Role.PLATFORM_OWNER,
            User.Role.RETAILER_ADMIN,
            User.Role.BRANCH_ADMIN,
        ]


# -----------------------------------------------------------#
# Inventory Object-Level Permission
# -----------------------------------------------------------#

class HasInventoryObjectAccess(BasePermission):

    message = "You cannot access this inventory record."

    def has_object_permission(self, request, view, obj):

        user = request.user

        if not user.is_authenticated or not user.is_active:
            return False

        if user.role == User.Role.PLATFORM_OWNER:

            return request.method in SAFE_METHODS

        # Identify the retailer and branch of the object.
        branch_id = None

        if isinstance(obj, MedicineBatch):

            retailer_id = obj.medicine.retailer_id

        elif isinstance(obj, InventoryStock):

            retailer_id = obj.branch.retailer_id
            branch_id = obj.branch_id

        elif isinstance(obj, StockMovement):

            retailer_id = (
                obj.inventory_stock.branch.retailer_id
            )

            branch_id = obj.inventory_stock.branch_id

        elif isinstance(obj, StockLevelSetting):

            retailer_id = obj.branch.retailer_id
            branch_id = obj.branch_id

        else:

            return False

        # Prevent cross-retailer access.
        if (
            not user.retailer_id
            or user.retailer_id != retailer_id
        ):
            return False

        # Retailer Admin can access all own branches.
        if user.role == User.Role.RETAILER_ADMIN:
            return True

        # Shared medicine batches belong to the retailer.
        if isinstance(obj, MedicineBatch):

            return (
                user.branch_id is not None
                and request.method in SAFE_METHODS
                and user.role in [
                    User.Role.BRANCH_ADMIN,
                    User.Role.PHARMACIST,
                    User.Role.CASHIER,
                    User.Role.STAFF,
                ]
            )

        # Branch-level users must belong to the same branch.
        if (
            not user.branch_id
            or user.branch_id != branch_id
        ):
            return False

        if user.role == User.Role.BRANCH_ADMIN:
            return True

        # Other branch users have read-only access.
        return (
            request.method in SAFE_METHODS
            and user.role in [
                User.Role.PHARMACIST,
                User.Role.CASHIER,
                User.Role.STAFF,
            ]
        )


# -----------------------------------------------------------#
# Subscription Branch Access Validation
# -----------------------------------------------------------#

def validate_inventory_subscription_branch(user, branch):

    if not user.is_authenticated or not user.is_active:

        raise PermissionDenied(
            "An active authenticated user is required."
        )

    if user.role not in [
        User.Role.RETAILER_ADMIN,
        User.Role.BRANCH_ADMIN,
    ]:

        raise PermissionDenied(
            "You do not have permission to manage inventory."
        )

    if user.retailer_id != branch.retailer_id:

        raise PermissionDenied(
            "You cannot manage another retailer's branch."
        )

    if (
        user.role == User.Role.BRANCH_ADMIN
        and user.branch_id != branch.id
    ):

        raise PermissionDenied(
            "You can only manage your assigned branch."
        )

    today = timezone.localdate()

    subscriptions = Subscription.objects.filter(
        retailer_id=user.retailer_id,
        status=Subscription.Status.ACTIVE,
        start_date__lte=today,
        end_date__gte=today,
        retailer__is_active=True,
        plan__is_active=True,
    )

    # Active paid subscription allows authorized branch access.
    if subscriptions.filter(
        plan__is_trial=False,
    ).exists():

        return

    # Trial subscription allows only its selected trial branch.
    if subscriptions.filter(
        plan__is_trial=True,
        trial_branch_id=branch.id,
    ).exists():

        return

    raise PermissionDenied(
        "An active subscription with access to this "
        "branch is required."
    )
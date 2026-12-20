# -----------------------------------------------------------#
# Imports
# -----------------------------------------------------------#

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from rest_framework.exceptions import (
    PermissionDenied,
    ValidationError,
)

from rest_framework.generics import get_object_or_404

from accounts.models import User
from accounts.permissions import IsSubscriptionActiveOrReadOnly

from audit_logs.models import AuditLog
from audit_logs.services import create_audit_log

from .models import (
    MedicineBatch,
    InventoryStock,
    StockMovement,
    StockLevelSetting,
)

from .serializers import (
    MedicineBatchSerializer,
    InventoryStockSerializer,
    OpeningStockSerializer,
    StockInSerializer,
    StockOutSerializer,
    StockAdjustmentSerializer,
    DamagedStockSerializer,
    ExpiredStockSerializer,
    StockMovementSerializer,
    StockLevelSettingSerializer,
    InventoryStatusSerializer,
)

from .permissions import (
    CanViewInventory,
    CanManageInventory,
    CanViewOrManageInventory,
    CanManageMedicineBatch,
    CanViewStockMovement,
    HasInventoryObjectAccess,
    validate_inventory_subscription_branch,
)

from .services import (
    add_opening_stock,
    stock_in,
    stock_out,
    adjust_stock,
    remove_damaged_stock,
    remove_expired_stock,
)


# -----------------------------------------------------------#
# Common Inventory Access Validation
# -----------------------------------------------------------#

def validate_inventory_user(user):

    if user.role == User.Role.PLATFORM_OWNER:
        return

    if not user.retailer_id or not user.retailer.is_active:
        raise PermissionDenied(
            "Your retailer account is inactive or unavailable."
        )

    if user.role != User.Role.RETAILER_ADMIN:

        if (
            not user.branch_id
            or user.branch.retailer_id != user.retailer_id
        ):
            raise PermissionDenied(
                "Your account is not linked to a valid branch."
            )


# -----------------------------------------------------------#
# Medicine Batch Queryset
# -----------------------------------------------------------#

def get_batch_queryset(user):

    validate_inventory_user(user)

    queryset = MedicineBatch.objects.select_related(
        "medicine",
        "medicine__retailer",
    )

    if user.role == User.Role.PLATFORM_OWNER:
        return queryset

    return queryset.filter(
        medicine__retailer_id=user.retailer_id
    )


# -----------------------------------------------------------#
# Inventory Stock Queryset
# -----------------------------------------------------------#

def get_stock_queryset(user):

    validate_inventory_user(user)

    queryset = InventoryStock.objects.select_related(
        "branch",
        "branch__retailer",
        "batch",
        "batch__medicine",
    )

    if user.role == User.Role.PLATFORM_OWNER:
        return queryset

    queryset = queryset.filter(
        branch__retailer_id=user.retailer_id,
        batch__medicine__retailer_id=user.retailer_id,
    )

    if user.role == User.Role.RETAILER_ADMIN:
        return queryset

    return queryset.filter(
        branch_id=user.branch_id
    )


# -----------------------------------------------------------#
# Stock Movement Queryset
# -----------------------------------------------------------#

def get_movement_queryset(user):

    queryset = StockMovement.objects.select_related(
        "inventory_stock",
        "inventory_stock__branch",
        "inventory_stock__batch",
        "inventory_stock__batch__medicine",
        "performed_by",
    )

    return queryset.filter(
        inventory_stock__in=get_stock_queryset(user)
    )


# -----------------------------------------------------------#
# Stock Level Setting Queryset
# -----------------------------------------------------------#

def get_stock_level_queryset(user):

    validate_inventory_user(user)

    queryset = StockLevelSetting.objects.select_related(
        "branch",
        "branch__retailer",
        "medicine",
    )

    if user.role == User.Role.PLATFORM_OWNER:
        return queryset

    queryset = queryset.filter(
        branch__retailer_id=user.retailer_id,
        medicine__retailer_id=user.retailer_id,
    )

    if user.role == User.Role.RETAILER_ADMIN:
        return queryset

    return queryset.filter(
        branch_id=user.branch_id
    )


# -----------------------------------------------------------#
# Purchase Cost Access
# -----------------------------------------------------------#

def can_view_purchase_cost(user):

    return user.role in [
        User.Role.PLATFORM_OWNER,
        User.Role.RETAILER_ADMIN,
        User.Role.BRANCH_ADMIN,
    ]


# -----------------------------------------------------------#
# Inventory Stock Response
# -----------------------------------------------------------#

def serialize_inventory_stock(stock, user, many=False):

    data = InventoryStockSerializer(
        stock,
        many=many,
    ).data

    if can_view_purchase_cost(user):
        return data

    records = data if many else [data]

    for record in records:

        record.pop("purchase_price", None)
        record.pop("stock_value", None)

    return data


# -----------------------------------------------------------#
# Shared Batch Write Access
# -----------------------------------------------------------#

def validate_batch_write_access(user):

    validate_inventory_user(user)

    if user.role == User.Role.BRANCH_ADMIN:

        validate_inventory_subscription_branch(
            user,
            user.branch,
        )


# -----------------------------------------------------------#
# Inventory Audit Log Helper
# -----------------------------------------------------------#

def log_inventory_action(
    user,
    action,
    object_id,
    object_name,
    retailer,
    branch=None,
    old_values=None,
    new_values=None,
    description="",
):

    return create_audit_log(
        module=AuditLog.Module.INVENTORY,
        user=user,
        action=action,
        object_id=object_id,
        object_name=object_name,
        retailer=retailer,
        branch=branch,
        old_values=old_values,
        new_values=new_values,
        description=description,
    )


# -----------------------------------------------------------#
# Base Inventory View
# -----------------------------------------------------------#

class BaseInventoryView(APIView):

    def initial(self, request, *args, **kwargs):

        super().initial(request, *args, **kwargs)

        validate_inventory_user(request.user)

# -----------------------------------------------------------#
# Medicine Batch List and Create
# -----------------------------------------------------------#

class MedicineBatchListCreateView(BaseInventoryView):

    permission_classes = [
        CanManageMedicineBatch,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    def get(self, request):

        batches = get_batch_queryset(request.user)

        serializer = MedicineBatchSerializer(
            batches,
            many=True,
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    @transaction.atomic
    def post(self, request):

        validate_batch_write_access(request.user)

        serializer = MedicineBatchSerializer(
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        batch = serializer.save()

        log_inventory_action(
            user=request.user,
            action=AuditLog.Action.CREATE,
            object_id=batch.id,
            object_name=str(batch),
            retailer=batch.medicine.retailer,
            branch=request.user.branch,
            new_values=MedicineBatchSerializer(batch).data,
            description="Medicine batch created.",
        )

        return Response(
            {
                "message": "Medicine batch created successfully.",
                "batch": MedicineBatchSerializer(batch).data,
            },
            status=status.HTTP_201_CREATED,
        )


# -----------------------------------------------------------#
# Medicine Batch Detail, Update and Delete
# -----------------------------------------------------------#

class MedicineBatchDetailView(BaseInventoryView):

    permission_classes = [
        CanManageMedicineBatch,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    def get_batch(self, request, batch_id, lock=False):

        queryset = get_batch_queryset(request.user)

        if lock:
            queryset = queryset.select_for_update(of=("self",))

        batch = get_object_or_404(
            queryset,
            id=batch_id,
        )

        self.check_object_permissions(request, batch)

        return batch

    def get(self, request, batch_id):

        batch = self.get_batch(request, batch_id)

        return Response(
            MedicineBatchSerializer(batch).data,
            status=status.HTTP_200_OK,
        )

    @transaction.atomic
    def put(self, request, batch_id):

        batch = self.get_batch(
            request,
            batch_id,
            lock=True,
        )

        old_values = MedicineBatchSerializer(batch).data

        serializer = MedicineBatchSerializer(
            batch,
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        batch = serializer.save()

        new_values = MedicineBatchSerializer(batch).data

        log_inventory_action(
            user=request.user,
            action=AuditLog.Action.UPDATE,
            object_id=batch.id,
            object_name=str(batch),
            retailer=batch.medicine.retailer,
            branch=request.user.branch,
            old_values=old_values,
            new_values=new_values,
            description="Medicine batch updated.",
        )

        return Response(
            {
                "message": "Medicine batch updated successfully.",
                "batch": new_values,
            },
            status=status.HTTP_200_OK,
        )

    @transaction.atomic
    def delete(self, request, batch_id):

        batch = self.get_batch(
            request,
            batch_id,
            lock=True,
        )

        if batch.inventory_stocks.exists():

            return Response(
                {
                    "error": (
                        "Cannot delete this batch because inventory "
                        "records are linked to it. Deactivate it instead."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        batch_id = batch.id
        batch_name = str(batch)
        retailer = batch.medicine.retailer

        old_values = MedicineBatchSerializer(batch).data

        try:

            with transaction.atomic():
                batch.delete()

        except ProtectedError:

            return Response(
                {
                    "error": "This medicine batch is linked to other records."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        log_inventory_action(
            user=request.user,
            action=AuditLog.Action.DELETE,
            object_id=batch_id,
            object_name=batch_name,
            retailer=retailer,
            branch=request.user.branch,
            old_values=old_values,
            description="Medicine batch deleted.",
        )

        return Response(
            {
                "message": "Medicine batch deleted successfully."
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Medicine Batch Status
# -----------------------------------------------------------#

class MedicineBatchStatusView(BaseInventoryView):

    permission_classes = [
        CanManageMedicineBatch,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    @transaction.atomic
    def patch(self, request, batch_id):

        batch = get_object_or_404(
            get_batch_queryset(request.user).select_for_update(
                of=("self",)
            ),
            id=batch_id,
        )

        self.check_object_permissions(request, batch)

        serializer = InventoryStatusSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        is_active = serializer.validated_data["is_active"]

        if batch.is_active == is_active:

            return Response(
                {"message": "Batch already has this status."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if is_active and not batch.medicine.is_active:

            raise ValidationError(
                {
                    "error": "Cannot activate a batch of an inactive medicine."
                }
            )

        old_values = {
            "is_active": batch.is_active,
        }

        batch.is_active = is_active

        batch.save(
            update_fields=["is_active", "updated_at"]
        )

        action = (
            AuditLog.Action.ACTIVATE
            if is_active
            else AuditLog.Action.DEACTIVATE
        )

        log_inventory_action(
            user=request.user,
            action=action,
            object_id=batch.id,
            object_name=str(batch),
            retailer=batch.medicine.retailer,
            branch=request.user.branch,
            old_values=old_values,
            new_values={"is_active": batch.is_active},
            description="Medicine batch status changed.",
        )

        return Response(
            {
                "message": (
                    "Medicine batch activated successfully."
                    if is_active
                    else "Medicine batch deactivated successfully."
                ),
                "batch": MedicineBatchSerializer(batch).data,
            },
            status=status.HTTP_200_OK,
        )

# -----------------------------------------------------------#
# Inventory Stock List and Create
# -----------------------------------------------------------#

class InventoryStockListCreateView(BaseInventoryView):

    permission_classes = [
        CanViewOrManageInventory,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    def get(self, request):

        stocks = get_stock_queryset(request.user)

        return Response(
            serialize_inventory_stock(
                stocks,
                request.user,
                many=True,
            ),
            status=status.HTTP_200_OK,
        )

    @transaction.atomic
    def post(self, request):

        serializer = InventoryStockSerializer(
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        branch = serializer.validated_data["branch"]

        validate_inventory_subscription_branch(
            request.user,
            branch,
        )

        stock = serializer.save()

        log_inventory_action(
            user=request.user,
            action=AuditLog.Action.CREATE,
            object_id=stock.id,
            object_name=str(stock),
            retailer=stock.branch.retailer,
            branch=stock.branch,
            new_values=InventoryStockSerializer(stock).data,
            description="Inventory stock record created.",
        )

        return Response(
            {
                "message": "Inventory stock created successfully.",
                "stock": InventoryStockSerializer(stock).data,
            },
            status=status.HTTP_201_CREATED,
        )


# -----------------------------------------------------------#
# Inventory Stock Detail and Price Update
# -----------------------------------------------------------#

class InventoryStockDetailView(BaseInventoryView):

    permission_classes = [
        CanViewOrManageInventory,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    def get_stock(self, request, stock_id, lock=False):

        queryset = get_stock_queryset(request.user)

        if lock:
            queryset = queryset.select_for_update(of=("self",))

        stock = get_object_or_404(
            queryset,
            id=stock_id,
        )

        self.check_object_permissions(request, stock)

        return stock

    def get(self, request, stock_id):

        stock = self.get_stock(request, stock_id)

        return Response(
            serialize_inventory_stock(
                stock,
                request.user,
            ),
            status=status.HTTP_200_OK,
        )

    def put(self, request, stock_id):

        return self.update_stock(
            request,
            stock_id,
            partial=False,
        )

    def patch(self, request, stock_id):

        return self.update_stock(
            request,
            stock_id,
            partial=True,
        )

    @transaction.atomic
    def update_stock(self, request, stock_id, partial):

        stock = self.get_stock(
            request,
            stock_id,
            lock=True,
        )

        validate_inventory_subscription_branch(
            request.user,
            stock.branch,
        )

        old_values = InventoryStockSerializer(stock).data

        serializer = InventoryStockSerializer(
            stock,
            data=request.data,
            partial=partial,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        stock = serializer.save()

        new_values = InventoryStockSerializer(stock).data

        log_inventory_action(
            user=request.user,
            action=AuditLog.Action.UPDATE,
            object_id=stock.id,
            object_name=str(stock),
            retailer=stock.branch.retailer,
            branch=stock.branch,
            old_values=old_values,
            new_values=new_values,
            description="Inventory stock prices updated.",
        )

        return Response(
            {
                "message": "Inventory stock updated successfully.",
                "stock": new_values,
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Inventory Stock Status
# -----------------------------------------------------------#

class InventoryStockStatusView(BaseInventoryView):

    permission_classes = [
        CanManageInventory,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    @transaction.atomic
    def patch(self, request, stock_id):

        stock = get_object_or_404(
            get_stock_queryset(request.user).select_for_update(
                of=("self",)
            ),
            id=stock_id,
        )

        self.check_object_permissions(request, stock)

        validate_inventory_subscription_branch(
            request.user,
            stock.branch,
        )

        serializer = InventoryStatusSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        is_active = serializer.validated_data["is_active"]

        if stock.is_active == is_active:

            return Response(
                {"message": "Stock already has this status."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if is_active:

            if (
                not stock.branch.is_active
                or not stock.batch.is_active
                or not stock.batch.medicine.is_active
                or stock.batch.is_expired
            ):

                raise ValidationError(
                    {
                        "error": (
                            "Cannot activate stock linked to an inactive "
                            "branch, medicine, batch or expired batch."
                        )
                    }
                )

        old_values = {
            "is_active": stock.is_active,
        }

        stock.is_active = is_active

        stock.save(
            update_fields=["is_active", "updated_at"]
        )

        action = (
            AuditLog.Action.ACTIVATE
            if is_active
            else AuditLog.Action.DEACTIVATE
        )

        log_inventory_action(
            user=request.user,
            action=action,
            object_id=stock.id,
            object_name=str(stock),
            retailer=stock.branch.retailer,
            branch=stock.branch,
            old_values=old_values,
            new_values={"is_active": stock.is_active},
            description="Inventory stock status changed.",
        )

        return Response(
            {
                "message": (
                    "Inventory stock activated successfully."
                    if is_active
                    else "Inventory stock deactivated successfully."
                ),
                "stock": InventoryStockSerializer(stock).data,
            },
            status=status.HTTP_200_OK,
        )

# -----------------------------------------------------------#
# Base Stock Operation View
# -----------------------------------------------------------#

class BaseStockOperationView(BaseInventoryView):

    permission_classes = [
        CanManageInventory,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    serializer_class = None
    success_message = ""

    def perform_operation(self, stock, user, validated_data):

        raise NotImplementedError(
            "Stock operation must be implemented."
        )

    @transaction.atomic
    def post(self, request, stock_id):

        stock = get_object_or_404(
            get_stock_queryset(request.user).select_for_update(
                of=("self",)
            ),
            id=stock_id,
        )

        self.check_object_permissions(request, stock)

        validate_inventory_subscription_branch(
            request.user,
            stock.branch,
        )

        serializer = self.serializer_class(
            data=request.data,
            context={
                "request": request,
                "inventory_stock": stock,
            },
        )

        serializer.is_valid(raise_exception=True)

        old_values = {
            "quantity": str(stock.quantity),
            "purchase_price": str(stock.purchase_price),
        }

        stock, movement = self.perform_operation(
            stock,
            request.user,
            serializer.validated_data,
        )

        new_values = {
            "quantity": str(stock.quantity),
            "purchase_price": str(stock.purchase_price),
            "movement_id": movement.id,
            "movement_type": movement.movement_type,
            "movement_quantity": str(movement.quantity),
            "unit_cost": str(movement.unit_cost),
            "actual_purchase_price": (
                str(movement.actual_purchase_price)
                if movement.actual_purchase_price is not None
                else None
            ),
            "remarks": movement.remarks,
        }

        log_inventory_action(
            user=request.user,
            action=AuditLog.Action.UPDATE,
            object_id=stock.id,
            object_name=str(stock),
            retailer=stock.branch.retailer,
            branch=stock.branch,
            old_values=old_values,
            new_values=new_values,
            description=self.success_message,
        )

        return Response(
            {
                "message": self.success_message,
                "stock": InventoryStockSerializer(stock).data,
                "movement": StockMovementSerializer(movement).data,
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Opening Stock
# -----------------------------------------------------------#

class OpeningStockView(BaseStockOperationView):

    serializer_class = OpeningStockSerializer

    success_message = "Opening stock added successfully."

    def perform_operation(self, stock, user, validated_data):

        return add_opening_stock(
            inventory_stock_id=stock.id,
            quantity=validated_data["quantity"],
            performed_by=user,
            remarks=validated_data.get("remarks", ""),
        )


# -----------------------------------------------------------#
# Stock In
# -----------------------------------------------------------#

class StockInView(BaseStockOperationView):

    serializer_class = StockInSerializer

    success_message = "Stock added successfully."

    def perform_operation(self, stock, user, validated_data):

        return stock_in(
            inventory_stock_id=stock.id,
            quantity=validated_data["quantity"],
            purchase_price=validated_data["purchase_price"],
            performed_by=user,
            remarks=validated_data.get("remarks", ""),
        )


# -----------------------------------------------------------#
# Stock Out
# -----------------------------------------------------------#

class StockOutView(BaseStockOperationView):

    serializer_class = StockOutSerializer

    success_message = "Stock deducted successfully."

    def perform_operation(self, stock, user, validated_data):

        return stock_out(
            inventory_stock_id=stock.id,
            quantity=validated_data["quantity"],
            performed_by=user,
            remarks=validated_data.get("remarks", ""),
        )


# -----------------------------------------------------------#
# Stock Adjustment
# -----------------------------------------------------------#

class StockAdjustmentView(BaseStockOperationView):

    serializer_class = StockAdjustmentSerializer

    success_message = "Stock adjusted successfully."

    def perform_operation(self, stock, user, validated_data):

        return adjust_stock(
            inventory_stock_id=stock.id,
            adjustment_type=validated_data["adjustment_type"],
            quantity=validated_data["quantity"],
            performed_by=user,
            remarks=validated_data["remarks"],
            unit_cost=validated_data.get("unit_cost"),
        )


# -----------------------------------------------------------#
# Damaged Stock
# -----------------------------------------------------------#

class DamagedStockView(BaseStockOperationView):

    serializer_class = DamagedStockSerializer

    success_message = "Damaged stock removed successfully."

    def perform_operation(self, stock, user, validated_data):

        return remove_damaged_stock(
            inventory_stock_id=stock.id,
            quantity=validated_data["quantity"],
            performed_by=user,
            remarks=validated_data["remarks"],
        )


# -----------------------------------------------------------#
# Expired Stock
# -----------------------------------------------------------#

class ExpiredStockView(BaseStockOperationView):

    serializer_class = ExpiredStockSerializer

    success_message = "Expired stock removed successfully."

    def perform_operation(self, stock, user, validated_data):

        return remove_expired_stock(
            inventory_stock_id=stock.id,
            quantity=validated_data["quantity"],
            performed_by=user,
            remarks=validated_data["remarks"],
        )


# -----------------------------------------------------------#
# Stock Movement List
# -----------------------------------------------------------#

class StockMovementListView(BaseInventoryView):

    permission_classes = [
        CanViewStockMovement,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    def get(self, request):

        movements = get_movement_queryset(request.user)

        serializer = StockMovementSerializer(
            movements,
            many=True,
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Stock Movement Detail
# -----------------------------------------------------------#

class StockMovementDetailView(BaseInventoryView):

    permission_classes = [
        CanViewStockMovement,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    def get(self, request, movement_id):

        movement = get_object_or_404(
            get_movement_queryset(request.user),
            id=movement_id,
        )

        self.check_object_permissions(
            request,
            movement,
        )

        return Response(
            StockMovementSerializer(movement).data,
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Stock Level Setting List and Create
# -----------------------------------------------------------#

class StockLevelSettingListCreateView(BaseInventoryView):

    permission_classes = [
        CanViewOrManageInventory,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    def get(self, request):

        settings = get_stock_level_queryset(request.user)

        serializer = StockLevelSettingSerializer(
            settings,
            many=True,
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    @transaction.atomic
    def post(self, request):

        serializer = StockLevelSettingSerializer(
            data=request.data,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        validate_inventory_subscription_branch(
            request.user,
            serializer.validated_data["branch"],
        )

        setting = serializer.save()

        log_inventory_action(
            user=request.user,
            action=AuditLog.Action.CREATE,
            object_id=setting.id,
            object_name=str(setting),
            retailer=setting.branch.retailer,
            branch=setting.branch,
            new_values=StockLevelSettingSerializer(setting).data,
            description="Minimum stock level created.",
        )

        return Response(
            {
                "message": "Minimum stock level created successfully.",
                "stock_level": StockLevelSettingSerializer(setting).data,
            },
            status=status.HTTP_201_CREATED,
        )


# -----------------------------------------------------------#
# Stock Level Setting Detail and Update
# -----------------------------------------------------------#

class StockLevelSettingDetailView(BaseInventoryView):

    permission_classes = [
        CanViewOrManageInventory,
        IsSubscriptionActiveOrReadOnly,
        HasInventoryObjectAccess,
    ]

    def get_setting(self, request, setting_id, lock=False):

        queryset = get_stock_level_queryset(request.user)

        if lock:
            queryset = queryset.select_for_update(of=("self",))

        setting = get_object_or_404(
            queryset,
            id=setting_id,
        )

        self.check_object_permissions(
            request,
            setting,
        )

        return setting

    def get(self, request, setting_id):

        setting = self.get_setting(
            request,
            setting_id,
        )

        return Response(
            StockLevelSettingSerializer(setting).data,
            status=status.HTTP_200_OK,
        )

    def put(self, request, setting_id):

        return self.update_setting(
            request,
            setting_id,
            partial=False,
        )

    def patch(self, request, setting_id):

        return self.update_setting(
            request,
            setting_id,
            partial=True,
        )

    @transaction.atomic
    def update_setting(self, request, setting_id, partial):

        setting = self.get_setting(
            request,
            setting_id,
            lock=True,
        )

        validate_inventory_subscription_branch(
            request.user,
            setting.branch,
        )

        old_values = StockLevelSettingSerializer(setting).data

        serializer = StockLevelSettingSerializer(
            setting,
            data=request.data,
            partial=partial,
            context={"request": request},
        )

        serializer.is_valid(raise_exception=True)

        setting = serializer.save()

        new_values = StockLevelSettingSerializer(setting).data

        log_inventory_action(
            user=request.user,
            action=AuditLog.Action.UPDATE,
            object_id=setting.id,
            object_name=str(setting),
            retailer=setting.branch.retailer,
            branch=setting.branch,
            old_values=old_values,
            new_values=new_values,
            description="Minimum stock level updated.",
        )

        return Response(
            {
                "message": "Minimum stock level updated successfully.",
                "stock_level": new_values,
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Medicine Availability Helper
# -----------------------------------------------------------#

def get_medicine_availability(user):

    records = {}

    stocks = get_stock_queryset(user).filter(
        branch__is_active=True,
        batch__medicine__is_active=True,
    )

    settings = get_stock_level_queryset(user).filter(
        branch__is_active=True,
        medicine__is_active=True,
    )

    for setting in settings:

        key = (
            setting.branch_id,
            setting.medicine_id,
        )

        records[key] = {
            "branch_id": setting.branch_id,
            "branch_name": setting.branch.name,
            "medicine_id": setting.medicine_id,
            "medicine_name": setting.medicine.name,
            "unit": setting.medicine.unit,
            "usable_quantity": Decimal("0.000"),
            "minimum_stock_level": setting.minimum_stock_level,
        }

    for stock in stocks:

        medicine = stock.batch.medicine

        key = (
            stock.branch_id,
            medicine.id,
        )

        if key not in records:

            records[key] = {
                "branch_id": stock.branch_id,
                "branch_name": stock.branch.name,
                "medicine_id": medicine.id,
                "medicine_name": medicine.name,
                "unit": medicine.unit,
                "usable_quantity": Decimal("0.000"),
                "minimum_stock_level": None,
            }

        records[key]["usable_quantity"] += stock.usable_quantity

    return list(records.values())


# -----------------------------------------------------------#
# Availability Response Helper
# -----------------------------------------------------------#

def serialize_availability(records):

    return [
        {
            **record,
            "usable_quantity": str(record["usable_quantity"]),
            "minimum_stock_level": (
                str(record["minimum_stock_level"])
                if record["minimum_stock_level"] is not None
                else None
            ),
        }
        for record in records
    ]


# -----------------------------------------------------------#
# Low Stock View
# -----------------------------------------------------------#

class LowStockView(BaseInventoryView):

    permission_classes = [
        CanViewInventory,
        IsSubscriptionActiveOrReadOnly,
    ]

    def get(self, request):

        records = get_medicine_availability(request.user)

        low_stock = [
            record
            for record in records
            if (
                record["minimum_stock_level"] is not None
                and record["usable_quantity"] > 0
                and record["usable_quantity"]
                <= record["minimum_stock_level"]
            )
        ]

        return Response(
            {
                "count": len(low_stock),
                "data": serialize_availability(low_stock),
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Out of Stock View
# -----------------------------------------------------------#

class OutOfStockView(BaseInventoryView):

    permission_classes = [
        CanViewInventory,
        IsSubscriptionActiveOrReadOnly,
    ]

    def get(self, request):

        records = get_medicine_availability(request.user)

        out_of_stock = [
            record
            for record in records
            if record["usable_quantity"] == 0
        ]

        return Response(
            {
                "count": len(out_of_stock),
                "data": serialize_availability(out_of_stock),
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Expired Inventory Stock View
# -----------------------------------------------------------#

class ExpiredInventoryView(BaseInventoryView):

    permission_classes = [
        CanViewInventory,
        IsSubscriptionActiveOrReadOnly,
    ]

    def get(self, request):

        today = timezone.localdate()

        stocks = get_stock_queryset(request.user).filter(
            batch__expiry_date__lt=today,
            quantity__gt=0,
        )

        return Response(
            {
                "count": stocks.count(),
                "data": serialize_inventory_stock(
                    stocks,
                    request.user,
                    many=True,
                ),
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Near Expiry Inventory View
# -----------------------------------------------------------#

class NearExpiryInventoryView(BaseInventoryView):

    permission_classes = [
        CanViewInventory,
        IsSubscriptionActiveOrReadOnly,
    ]

    def get(self, request):

        try:

            days = int(
                request.query_params.get("days", 30)
            )

        except (TypeError, ValueError):

            raise ValidationError(
                {"days": "Days must be an integer."}
            )

        if days not in [30, 60, 90]:

            raise ValidationError(
                {"days": "Allowed values are 30, 60 and 90."}
            )

        today = timezone.localdate()

        expiry_limit = today + timedelta(days=days)

        stocks = get_stock_queryset(request.user).filter(
            batch__expiry_date__gte=today,
            batch__expiry_date__lte=expiry_limit,
            quantity__gt=0,
        ).order_by("batch__expiry_date")

        return Response(
            {
                "days": days,
                "count": stocks.count(),
                "data": serialize_inventory_stock(
                    stocks,
                    request.user,
                    many=True,
                ),
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Inventory Summary View
# -----------------------------------------------------------#

class InventorySummaryView(BaseInventoryView):

    permission_classes = [
        CanViewInventory,
        IsSubscriptionActiveOrReadOnly,
    ]

    def get(self, request):

        today = timezone.localdate()

        expiry_limit = today + timedelta(days=30)

        stocks = get_stock_queryset(request.user)

        records = get_medicine_availability(request.user)

        total_medicines = len({
            record["medicine_id"]
            for record in records
        })

        total_batches = stocks.values(
            "batch_id"
        ).distinct().count()

        in_stock = sum(
            1
            for record in records
            if record["usable_quantity"] > 0
        )

        low_stock = sum(
            1
            for record in records
            if (
                record["minimum_stock_level"] is not None
                and record["usable_quantity"] > 0
                and record["usable_quantity"]
                <= record["minimum_stock_level"]
            )
        )

        out_of_stock = sum(
            1
            for record in records
            if record["usable_quantity"] == 0
        )

        expired_stock = stocks.filter(
            batch__expiry_date__lt=today,
            quantity__gt=0,
        ).count()

        near_expiry_stock = stocks.filter(
            batch__expiry_date__gte=today,
            batch__expiry_date__lte=expiry_limit,
            quantity__gt=0,
        ).count()

        data = {
            "total_medicines": total_medicines,
            "total_batches": total_batches,
            "total_inventory_records": stocks.count(),
            "total_branch_medicine_records": len(records),
            "in_stock": in_stock,
            "low_stock": low_stock,
            "out_of_stock": out_of_stock,
            "expired_stock": expired_stock,
            "near_expiry_stock": near_expiry_stock,
            "near_expiry_days": 30,
        }

        if can_view_purchase_cost(request.user):

            total_stock_value = Decimal("0.00")

            usable_stock_value = Decimal("0.00")

            for stock in stocks:

                total_stock_value += (
                    stock.quantity * stock.purchase_price
                )

                usable_stock_value += (
                    stock.usable_quantity * stock.purchase_price
                )

            data["total_stock_value"] = str(
                total_stock_value.quantize(Decimal("0.01"))
            )

            data["usable_stock_value"] = str(
                usable_stock_value.quantize(Decimal("0.01"))
            )

        return Response(
            data,
            status=status.HTTP_200_OK,
        )
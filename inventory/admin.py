from django.contrib import admin

from .models import (
    MedicineBatch,
    InventoryStock,
    StockMovement,
    StockLevelSetting,
)


# -----------------------------------------------------------#
# Read-Only Inventory Admin
# -----------------------------------------------------------#

class ReadOnlyInventoryAdmin(admin.ModelAdmin):

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# -----------------------------------------------------------#
# Medicine Batch Admin
# -----------------------------------------------------------#

@admin.register(MedicineBatch)
class MedicineBatchAdmin(ReadOnlyInventoryAdmin):

    list_display = (
        "id",
        "medicine",
        "batch_number",
        "manufacturing_date",
        "expiry_date",
        "is_expired",
        "is_active",
        "created_at",
    )

    list_filter = (
        "is_active",
        "manufacturing_date",
        "expiry_date",
        "medicine__retailer",
    )

    search_fields = (
        "medicine__name",
        "batch_number",
        "medicine__retailer__name",
    )

    list_select_related = (
        "medicine",
        "medicine__retailer",
    )

    ordering = ("expiry_date",)

    list_per_page = 25


# -----------------------------------------------------------#
# Inventory Stock Admin
# -----------------------------------------------------------#

@admin.register(InventoryStock)
class InventoryStockAdmin(ReadOnlyInventoryAdmin):

    list_display = (
        "id",
        "branch",
        "medicine",
        "batch",
        "quantity",
        "unit",
        "get_average_purchase_price",
        "selling_price",
        "mrp",
        "is_saleable",
        "is_active",
        "updated_at",
    )

    list_filter = (
        "branch__retailer",
        "branch",
        "is_active",
        "batch__medicine__category",
    )

    search_fields = (
        "branch__name",
        "batch__medicine__name",
        "batch__batch_number",
        "batch__medicine__barcode",
    )

    list_select_related = (
        "branch",
        "branch__retailer",
        "batch",
        "batch__medicine",
    )

    ordering = ("-created_at",)

    list_per_page = 25

    @admin.display(
        description="Average Purchase Price",
        ordering="purchase_price",
    )
    def get_average_purchase_price(self, obj):
        return obj.purchase_price


# -----------------------------------------------------------#
# Stock Movement Admin
# -----------------------------------------------------------#

@admin.register(StockMovement)
class StockMovementAdmin(ReadOnlyInventoryAdmin):

    list_display = (
        "id",
        "get_branch",
        "get_medicine",
        "get_batch_number",
        "movement_type",
        "quantity",
        "previous_quantity",
        "new_quantity",
        "actual_purchase_price",
        "unit_cost",
        "previous_average_purchase_price",
        "new_average_purchase_price",
        "performed_by",
        "created_at",
    )

    list_filter = (
        "movement_type",
        "created_at",
        "inventory_stock__branch__retailer",
        "inventory_stock__branch",
    )

    search_fields = (
        "inventory_stock__batch__medicine__name",
        "inventory_stock__batch__batch_number",
        "inventory_stock__branch__name",
        "performed_by__username",
        "remarks",
    )

    list_select_related = (
        "inventory_stock",
        "inventory_stock__branch",
        "inventory_stock__batch",
        "inventory_stock__batch__medicine",
        "performed_by",
    )

    ordering = ("-created_at", "-id")

    list_per_page = 25

    @admin.display(description="Branch")
    def get_branch(self, obj):
        return obj.inventory_stock.branch.name

    @admin.display(description="Medicine")
    def get_medicine(self, obj):
        return obj.inventory_stock.batch.medicine.name

    @admin.display(description="Batch Number")
    def get_batch_number(self, obj):
        return obj.inventory_stock.batch.batch_number


# -----------------------------------------------------------#
# Stock Level Setting Admin
# -----------------------------------------------------------#

@admin.register(StockLevelSetting)
class StockLevelSettingAdmin(ReadOnlyInventoryAdmin):

    list_display = (
        "id",
        "branch",
        "medicine",
        "minimum_stock_level",
        "created_at",
        "updated_at",
    )

    list_filter = (
        "branch__retailer",
        "branch",
    )

    search_fields = (
        "branch__name",
        "medicine__name",
        "medicine__barcode",
    )

    list_select_related = (
        "branch",
        "branch__retailer",
        "medicine",
    )

    ordering = ("medicine__name",)

    list_per_page = 25
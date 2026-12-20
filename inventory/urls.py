from django.urls import path

from .views import (
    MedicineBatchListCreateView,
    MedicineBatchDetailView,
    MedicineBatchStatusView,
    InventoryStockListCreateView,
    InventoryStockDetailView,
    InventoryStockStatusView,
    OpeningStockView,
    StockInView,
    StockOutView,
    StockAdjustmentView,
    DamagedStockView,
    ExpiredStockView,
    StockMovementListView,
    StockMovementDetailView,
    StockLevelSettingListCreateView,
    StockLevelSettingDetailView,
    LowStockView,
    OutOfStockView,
    ExpiredInventoryView,
    NearExpiryInventoryView,
    InventorySummaryView,
)


urlpatterns = [

    # -----------------------------------------------------------#
    # Medicine Batch APIs
    # -----------------------------------------------------------#

    path(
        "batches/",
        MedicineBatchListCreateView.as_view(),
        name="medicine-batch-list-create",
    ),

    path(
        "batches/<int:batch_id>/",
        MedicineBatchDetailView.as_view(),
        name="medicine-batch-detail",
    ),

    path(
        "batches/<int:batch_id>/status/",
        MedicineBatchStatusView.as_view(),
        name="medicine-batch-status",
    ),


    # -----------------------------------------------------------#
    # Inventory Stock APIs
    # -----------------------------------------------------------#

    path(
        "stocks/",
        InventoryStockListCreateView.as_view(),
        name="inventory-stock-list-create",
    ),

    path(
        "stocks/<int:stock_id>/",
        InventoryStockDetailView.as_view(),
        name="inventory-stock-detail",
    ),

    path(
        "stocks/<int:stock_id>/status/",
        InventoryStockStatusView.as_view(),
        name="inventory-stock-status",
    ),


    # -----------------------------------------------------------#
    # Stock Operation APIs
    # -----------------------------------------------------------#

    path(
        "stocks/<int:stock_id>/opening-stock/",
        OpeningStockView.as_view(),
        name="opening-stock",
    ),

    path(
        "stocks/<int:stock_id>/stock-in/",
        StockInView.as_view(),
        name="stock-in",
    ),

    path(
        "stocks/<int:stock_id>/stock-out/",
        StockOutView.as_view(),
        name="stock-out",
    ),

    path(
        "stocks/<int:stock_id>/adjust/",
        StockAdjustmentView.as_view(),
        name="stock-adjustment",
    ),

    path(
        "stocks/<int:stock_id>/damaged/",
        DamagedStockView.as_view(),
        name="damaged-stock",
    ),

    path(
        "stocks/<int:stock_id>/expired/",
        ExpiredStockView.as_view(),
        name="expired-stock",
    ),


    # -----------------------------------------------------------#
    # Stock Movement History APIs
    # -----------------------------------------------------------#

    path(
        "movements/",
        StockMovementListView.as_view(),
        name="stock-movement-list",
    ),

    path(
        "movements/<int:movement_id>/",
        StockMovementDetailView.as_view(),
        name="stock-movement-detail",
    ),


    # -----------------------------------------------------------#
    # Minimum Stock Level APIs
    # -----------------------------------------------------------#

    path(
        "stock-levels/",
        StockLevelSettingListCreateView.as_view(),
        name="stock-level-list-create",
    ),

    path(
        "stock-levels/<int:setting_id>/",
        StockLevelSettingDetailView.as_view(),
        name="stock-level-detail",
    ),


    # -----------------------------------------------------------#
    # Inventory Monitoring APIs
    # -----------------------------------------------------------#

    path(
        "low-stock/",
        LowStockView.as_view(),
        name="low-stock",
    ),

    path(
        "out-of-stock/",
        OutOfStockView.as_view(),
        name="out-of-stock",
    ),

    path(
        "expired/",
        ExpiredInventoryView.as_view(),
        name="expired-inventory",
    ),

    path(
        "near-expiry/",
        NearExpiryInventoryView.as_view(),
        name="near-expiry-inventory",
    ),


    # -----------------------------------------------------------#
    # Inventory Summary API
    # -----------------------------------------------------------#

    path(
        "summary/",
        InventorySummaryView.as_view(),
        name="inventory-summary",
    ),

]
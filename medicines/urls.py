
from django.urls import path
from .views import (
    MedicineCategoryListCreateView,
    MedicineCategoryDetailView,
    MedicineCategoryStatusView,
    ManufacturerListCreateView,
    ManufacturerDetailView,
    ManufacturerStatusView,
    MedicineListCreateView,
    MedicineDetailView,
    MedicineStatusView,
)


urlpatterns = [

    # -----------------------------------------------------------#
    # Medicine Category URLs
    # -----------------------------------------------------------#

    path(
        "categories/",
        MedicineCategoryListCreateView.as_view(),
        name="medicine-category-list-create",
    ),

    path(
        "categories/<int:category_id>/",
        MedicineCategoryDetailView.as_view(),
        name="medicine-category-detail",
    ),

    path(
        "categories/<int:category_id>/status/",
        MedicineCategoryStatusView.as_view(),
        name="medicine-category-status",
    ),

    # -----------------------------------------------------------#
    # Manufacturer URLs
    # -----------------------------------------------------------#

    path(
        "manufacturers/",
        ManufacturerListCreateView.as_view(),
        name="manufacturer-list-create",
    ),

    path(
        "manufacturers/<int:manufacturer_id>/",
        ManufacturerDetailView.as_view(),
        name="manufacturer-detail",
    ),

    path(
        "manufacturers/<int:manufacturer_id>/status/",
        ManufacturerStatusView.as_view(),
        name="manufacturer-status",
    ),

    # -----------------------------------------------------------#
    # Medicine URLs
    # -----------------------------------------------------------#

    path(
        "master/",
        MedicineListCreateView.as_view(),
        name="medicine-list-create",
    ),

    path(
        "master/<int:medicine_id>/",
        MedicineDetailView.as_view(),
        name="medicine-detail",
    ),

    path(
        "master/<int:medicine_id>/status/",
        MedicineStatusView.as_view(),
        name="medicine-status",
    ),

]

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from .models import (
    MedicineCategory,
    Manufacturer,
    Medicine,
)

from .serializers import (
    MedicineCategorySerializer,
    ManufacturerSerializer,
    MedicineSerializer,
)

from accounts.models import User
from accounts.permissions import (
    IsRetailerAdmin,
    IsBranchAdmin,
    IsSubscriptionActiveOrReadOnly,
)

from audit_logs.services import create_audit_log
from audit_logs.models import AuditLog


# -----------------------------------------------------------#
# Medicine Category List and Create
# -----------------------------------------------------------#

class MedicineCategoryListCreateView(APIView):

    permission_classes = [
        IsSubscriptionActiveOrReadOnly,
    ]

    def get(self, request):

        user = request.user

        if user.role == User.Role.PLATFORM_OWNER:
            categories = MedicineCategory.objects.all()

        elif user.retailer:
            categories = MedicineCategory.objects.filter(
                retailer=user.retailer
            )

        else:
            return Response(
                {"error": "Your account is not linked to a retailer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = MedicineCategorySerializer(
            categories,
            many=True,
            context={"request": request},
        )

        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):

        user = request.user

        if user.role == User.Role.PLATFORM_OWNER:
            return Response(
                {"error": "Platform Owner does not have permission to create categories."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "You do not have permission to create categories."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not user.retailer:
            return Response(
                {"error": "Your account is not linked to a retailer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = MedicineCategorySerializer(
            data=request.data,
            context={"request": request},
        )

        if serializer.is_valid():

            category = serializer.save(retailer=user.retailer)

            create_audit_log(
                module=AuditLog.Module.MEDICINES,
                user=user,
                action=AuditLog.Action.CREATE,
                object_id=category.id,
                object_name=category.name,
                retailer=category.retailer,
                branch=user.branch,
                new_values={
                    "name": category.name,
                    "description": category.description,
                    "is_active": category.is_active,
                },
                description="Medicine category created.",
            )

            return Response(
                {
                    "message": "Medicine category created successfully.",
                    "category": MedicineCategorySerializer(category).data,
                },
                status=status.HTTP_201_CREATED,
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )


# -----------------------------------------------------------#
# Medicine Category Detail, Update and Delete
# -----------------------------------------------------------#

class MedicineCategoryDetailView(APIView):

    permission_classes = [
        IsSubscriptionActiveOrReadOnly,
    ]

    def get_category(self, request, category_id):
        try:
            if request.user.role == User.Role.PLATFORM_OWNER:
                category = MedicineCategory.objects.get(id=category_id)
            else:
                category = MedicineCategory.objects.get(
                    id=category_id,
                    retailer=request.user.retailer,
                )

            return category

        except MedicineCategory.DoesNotExist:
            return None

    # GET: Retrieve a single category
    def get(self, request, category_id):

        category = self.get_category(request, category_id)

        if category is None:
            return Response(
                {"error": "Medicine category not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = MedicineCategorySerializer(category)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    # PUT: Update a category
    def put(self, request, category_id):

        if request.user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "You do not have permission to update categories."},
                status=status.HTTP_403_FORBIDDEN,
            )

        category = self.get_category(request, category_id)

        if category is None:
            return Response(
                {"error": "Medicine category not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        old_values = {
            "name": category.name,
            "description": category.description,
            "is_active": category.is_active,
        }

        serializer = MedicineCategorySerializer(
            category,
            data=request.data,
            context={"request": request},
        )

        if serializer.is_valid():

            category = serializer.save()

            new_values = {
                "name": category.name,
                "description": category.description,
                "is_active": category.is_active,
            }

            create_audit_log(
                module=AuditLog.Module.MEDICINES,
                user=request.user,
                action=AuditLog.Action.UPDATE,
                object_id=category.id,
                object_name=category.name,
                retailer=category.retailer,
                branch=request.user.branch,
                old_values=old_values,
                new_values=new_values,
                description="Medicine category updated.",
            )

            return Response(
                {
                    "message": "Medicine category updated successfully.",
                    "category": MedicineCategorySerializer(category).data,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    # DELETE: Delete a category
    def delete(self, request, category_id):

        if request.user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "You do not have permission to delete categories."},
                status=status.HTTP_403_FORBIDDEN,
            )

        category = self.get_category(request, category_id)

        if category is None:
            return Response(
                {"error": "Medicine category not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Prevent deletion if medicines are linked to this category
        if category.medicines.exists():
            return Response(
                {
                    "error": "Cannot delete this category because medicines are linked to it. Deactivate it instead."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        category_id = category.id
        category_name = category.name
        retailer = category.retailer

        category.delete()

        create_audit_log(
            module=AuditLog.Module.MEDICINES,
            user=request.user,
            action=AuditLog.Action.DELETE,
            object_id=category_id,
            object_name=category_name,
            retailer=retailer,
            branch=request.user.branch,
            description="Medicine category deleted.",
        )

        return Response(
            {"message": "Medicine category deleted successfully."},
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Medicine Category Status View
# -----------------------------------------------------------#

class MedicineCategoryStatusView(APIView):

    permission_classes = [IsSubscriptionActiveOrReadOnly]

    def patch(self, request, category_id):

        user = request.user

        # Only Retailer Admin can activate or deactivate
        if user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "Only Retailer Admin can change category status."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            category = MedicineCategory.objects.get(
                id=category_id,
                retailer=user.retailer,
            )

        except MedicineCategory.DoesNotExist:
            return Response(
                {"error": "Medicine category not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        is_active = request.data.get("is_active")

        if not isinstance(is_active, bool):
            return Response(
                {"error": "is_active must be true or false."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if category.is_active == is_active:
            return Response(
                {"message": "Category already has this status."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        old_values = {
            "is_active": category.is_active,
        }

        category.is_active = is_active
        category.save()

        new_values = {
            "is_active": category.is_active,
        }

        action = (
            AuditLog.Action.ACTIVATE
            if is_active
            else AuditLog.Action.DEACTIVATE
        )

        create_audit_log(
            user=user,
            action=action,
            module=AuditLog.Module.MEDICINES,
            object_id=category.id,
            description=f"Medicine category {category.name} status changed.",
            old_values=old_values,
            new_values=new_values,
        )

        return Response(
            {
                "message": (
                    "Category activated successfully."
                    if is_active
                    else "Category deactivated successfully."
                ),
                "data": MedicineCategorySerializer(category).data,
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Manufacturer List and Create
# -----------------------------------------------------------#

class ManufacturerListCreateView(APIView):

    permission_classes = [
        IsSubscriptionActiveOrReadOnly,
    ]

    def get(self, request):

        user = request.user

        if user.role == User.Role.PLATFORM_OWNER:
            manufacturers = Manufacturer.objects.all()

        elif user.retailer:
            manufacturers = Manufacturer.objects.filter(
                retailer=user.retailer
            )

        else:
            return Response(
                {"error": "Your account is not linked to a retailer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ManufacturerSerializer(
            manufacturers,
            many=True,
            context={"request": request},
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def post(self, request):

        user = request.user

        if user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "You do not have permission to create manufacturers."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not user.retailer:
            return Response(
                {"error": "Your account is not linked to a retailer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ManufacturerSerializer(
            data=request.data,
            context={"request": request},
        )

        if serializer.is_valid():

            manufacturer = serializer.save(
                retailer=user.retailer
            )

            create_audit_log(
                module=AuditLog.Module.MEDICINES,
                user=user,
                action=AuditLog.Action.CREATE,
                object_id=manufacturer.id,
                object_name=manufacturer.name,
                retailer=manufacturer.retailer,
                branch=user.branch,
                new_values={
                    "name": manufacturer.name,
                    "contact_person": manufacturer.contact_person,
                    "phone": manufacturer.phone,
                    "email": manufacturer.email,
                    "address": manufacturer.address,
                    "is_active": manufacturer.is_active,
                },
                description="Manufacturer created.",
            )

            return Response(
                {
                    "message": "Manufacturer created successfully.",
                    "manufacturer": ManufacturerSerializer(manufacturer).data,
                },
                status=status.HTTP_201_CREATED,
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )



# -----------------------------------------------------------#
# Manufacturer Detail, Update and Delete
# -----------------------------------------------------------#

class ManufacturerDetailView(APIView):

    permission_classes = [
        IsSubscriptionActiveOrReadOnly,
    ]

    def get_manufacturer(self, request, manufacturer_id):
        try:
            if request.user.role == User.Role.PLATFORM_OWNER:
                manufacturer = Manufacturer.objects.get(id=manufacturer_id)
            else:
                manufacturer = Manufacturer.objects.get(
                    id=manufacturer_id,
                    retailer=request.user.retailer,
                )

            return manufacturer

        except Manufacturer.DoesNotExist:
            return None

    # GET: Retrieve a single manufacturer
    def get(self, request, manufacturer_id):

        manufacturer = self.get_manufacturer(
            request, manufacturer_id
        )

        if manufacturer is None:
            return Response(
                {"error": "Manufacturer not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = ManufacturerSerializer(manufacturer)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    # PUT: Update a manufacturer
    def put(self, request, manufacturer_id):

        if request.user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "You do not have permission to update manufacturers."},
                status=status.HTTP_403_FORBIDDEN,
            )

        manufacturer = self.get_manufacturer(
            request, manufacturer_id
        )

        if manufacturer is None:
            return Response(
                {"error": "Manufacturer not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        old_values = {
            "name": manufacturer.name,
            "contact_person": manufacturer.contact_person,
            "phone": manufacturer.phone,
            "email": manufacturer.email,
            "address": manufacturer.address,
            "is_active": manufacturer.is_active,
        }

        serializer = ManufacturerSerializer(
            manufacturer,
            data=request.data,
            context={"request": request},
        )

        if serializer.is_valid():

            manufacturer = serializer.save()

            new_values = {
                "name": manufacturer.name,
                "contact_person": manufacturer.contact_person,
                "phone": manufacturer.phone,
                "email": manufacturer.email,
                "address": manufacturer.address,
                "is_active": manufacturer.is_active,
            }

            create_audit_log(
                module=AuditLog.Module.MEDICINES,
                user=request.user,
                action=AuditLog.Action.UPDATE,
                object_id=manufacturer.id,
                object_name=manufacturer.name,
                retailer=manufacturer.retailer,
                branch=request.user.branch,
                old_values=old_values,
                new_values=new_values,
                description="Manufacturer updated.",
            )

            return Response(
                {
                    "message": "Manufacturer updated successfully.",
                    "manufacturer": ManufacturerSerializer(manufacturer).data,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    # DELETE: Delete a manufacturer
    def delete(self, request, manufacturer_id):

        if request.user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "You do not have permission to delete manufacturers."},
                status=status.HTTP_403_FORBIDDEN,
            )

        manufacturer = self.get_manufacturer(
            request, manufacturer_id
        )

        if manufacturer is None:
            return Response(
                {"error": "Manufacturer not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if manufacturer.medicines.exists():
            return Response(
                {
                    "error": "Cannot delete this manufacturer because medicines are linked to it. Deactivate it instead."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        manufacturer_id = manufacturer.id
        manufacturer_name = manufacturer.name
        retailer = manufacturer.retailer

        manufacturer.delete()

        create_audit_log(
            module=AuditLog.Module.MEDICINES,
            user=request.user,
            action=AuditLog.Action.DELETE,
            object_id=manufacturer_id,
            object_name=manufacturer_name,
            retailer=retailer,
            branch=request.user.branch,
            description="Manufacturer deleted.",
        )

        return Response(
            {"message": "Manufacturer deleted successfully."},
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Manufacturer Status View
# -----------------------------------------------------------#

class ManufacturerStatusView(APIView):

    permission_classes = [IsSubscriptionActiveOrReadOnly]

    def patch(self, request, manufacturer_id):

        user = request.user

        # Only Retailer Admin can activate or deactivate
        if user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "Only Retailer Admin can change manufacturer status."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            manufacturer = Manufacturer.objects.get(
                id=manufacturer_id,
                retailer=user.retailer,
            )

        except Manufacturer.DoesNotExist:
            return Response(
                {"error": "Manufacturer not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        is_active = request.data.get("is_active")

        if not isinstance(is_active, bool):
            return Response(
                {"error": "is_active must be true or false."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if manufacturer.is_active == is_active:
            return Response(
                {"message": "Manufacturer already has this status."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        old_values = {
            "is_active": manufacturer.is_active,
        }

        manufacturer.is_active = is_active
        manufacturer.save()

        new_values = {
            "is_active": manufacturer.is_active,
        }

        action = (
            AuditLog.Action.ACTIVATE
            if is_active
            else AuditLog.Action.DEACTIVATE
        )

        create_audit_log(
            user=user,
            action=action,
            module=AuditLog.Module.MEDICINES,
            object_id=manufacturer.id,
            description=f"Manufacturer {manufacturer.name} status changed.",
            old_values=old_values,
            new_values=new_values,
        )

        return Response(
            {
                "message": (
                    "Manufacturer activated successfully."
                    if is_active
                    else "Manufacturer deactivated successfully."
                ),
                "data": ManufacturerSerializer(manufacturer).data,
            },
            status=status.HTTP_200_OK,
        )


# -----------------------------------------------------------#
# Medicine List and Create
# -----------------------------------------------------------#

class MedicineListCreateView(APIView):

    permission_classes = [
        IsSubscriptionActiveOrReadOnly,
    ]

    def get(self, request):

        user = request.user

        if user.role == User.Role.PLATFORM_OWNER:
            medicines = Medicine.objects.all()

        elif user.retailer:
            medicines = Medicine.objects.filter(
                retailer=user.retailer
            )

        else:
            return Response(
                {"error": "Your account is not linked to a retailer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = MedicineSerializer(
            medicines,
            many=True,
            context={"request": request},
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def post(self, request):

        user = request.user

        if user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "You do not have permission to create medicines."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not user.retailer:
            return Response(
                {"error": "Your account is not linked to a retailer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = MedicineSerializer(
            data=request.data,
            context={"request": request},
        )

        if serializer.is_valid():

            medicine = serializer.save(
                retailer=user.retailer
            )

            create_audit_log(
                module=AuditLog.Module.MEDICINES,
                user=user,
                action=AuditLog.Action.CREATE,
                object_id=medicine.id,
                object_name=medicine.name,
                retailer=medicine.retailer,
                branch=user.branch,
                new_values={
                    "name": medicine.name,
                    "generic_name": medicine.generic_name,
                    "category": medicine.category.name,
                    "manufacturer": (
                        medicine.manufacturer.name
                        if medicine.manufacturer else None
                    ),
                    "unit": medicine.unit,
                    "dosage_form": medicine.dosage_form,
                    "barcode": medicine.barcode,
                    "gst_percentage": str(medicine.gst_percentage),
                    "is_active": medicine.is_active,
                },
                description="Medicine created.",
            )

            return Response(
                {
                    "message": "Medicine created successfully.",
                    "medicine": MedicineSerializer(medicine).data,
                },
                status=status.HTTP_201_CREATED,
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )


# -----------------------------------------------------------#
# Medicine Detail, Update and Delete
# -----------------------------------------------------------#

class MedicineDetailView(APIView):

    permission_classes = [
        IsSubscriptionActiveOrReadOnly,
    ]

    def get_medicine(self, request, medicine_id):

        try:
            if request.user.role == User.Role.PLATFORM_OWNER:
                medicine = Medicine.objects.get(id=medicine_id)

            else:
                medicine = Medicine.objects.get(
                    id=medicine_id,
                    retailer=request.user.retailer,
                )

            return medicine

        except Medicine.DoesNotExist:
            return None

    # GET: Retrieve a single medicine
    def get(self, request, medicine_id):

        medicine = self.get_medicine(request, medicine_id)

        if medicine is None:
            return Response(
                {"error": "Medicine not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = MedicineSerializer(medicine)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    # PUT: Update a medicine
    def put(self, request, medicine_id):

        if request.user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "You do not have permission to update medicines."},
                status=status.HTTP_403_FORBIDDEN,
            )

        medicine = self.get_medicine(request, medicine_id)

        if medicine is None:
            return Response(
                {"error": "Medicine not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        old_values = {
            "name": medicine.name,
            "generic_name": medicine.generic_name,
            "category": medicine.category.name,
            "manufacturer": (
                medicine.manufacturer.name
                if medicine.manufacturer else None
            ),
            "unit": medicine.unit,
            "composition": medicine.composition,
            "strength": medicine.strength,
            "dosage_form": medicine.dosage_form,
            "barcode": medicine.barcode,
            "hsn_code": medicine.hsn_code,
            "gst_percentage": str(medicine.gst_percentage),
            "description": medicine.description,
            "is_active": medicine.is_active,
        }

        serializer = MedicineSerializer(
            medicine,
            data=request.data,
            context={"request": request},
        )

        if serializer.is_valid():

            medicine = serializer.save()

            new_values = {
                "name": medicine.name,
                "generic_name": medicine.generic_name,
                "category": medicine.category.name,
                "manufacturer": (
                    medicine.manufacturer.name
                    if medicine.manufacturer else None
                ),
                "unit": medicine.unit,
                "composition": medicine.composition,
                "strength": medicine.strength,
                "dosage_form": medicine.dosage_form,
                "barcode": medicine.barcode,
                "hsn_code": medicine.hsn_code,
                "gst_percentage": str(medicine.gst_percentage),
                "description": medicine.description,
                "is_active": medicine.is_active,
            }

            create_audit_log(
                module=AuditLog.Module.MEDICINES,
                user=request.user,
                action=AuditLog.Action.UPDATE,
                object_id=medicine.id,
                object_name=medicine.name,
                retailer=medicine.retailer,
                branch=request.user.branch,
                old_values=old_values,
                new_values=new_values,
                description="Medicine updated.",
            )

            return Response(
                {
                    "message": "Medicine updated successfully.",
                    "medicine": MedicineSerializer(medicine).data,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    # DELETE: Delete a medicine
    def delete(self, request, medicine_id):

        if request.user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "You do not have permission to delete medicines."},
                status=status.HTTP_403_FORBIDDEN,
            )

        medicine = self.get_medicine(request, medicine_id)

        if medicine is None:
            return Response(
                {"error": "Medicine not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        medicine_id = medicine.id
        medicine_name = medicine.name
        retailer = medicine.retailer

        medicine.delete()

        create_audit_log(
            module=AuditLog.Module.MEDICINES,
            user=request.user,
            action=AuditLog.Action.DELETE,
            object_id=medicine_id,
            object_name=medicine_name,
            retailer=retailer,
            branch=request.user.branch,
            description="Medicine deleted.",
        )

        return Response(
            {"message": "Medicine deleted successfully."},
            status=status.HTTP_200_OK,
        )

# -----------------------------------------------------------#
# Medicine Status (Activate / Deactivate)
# -----------------------------------------------------------#

class MedicineStatusView(APIView):

    permission_classes = [
        IsSubscriptionActiveOrReadOnly,
    ]

    def patch(self, request, medicine_id):

        user = request.user

        if user.role != User.Role.RETAILER_ADMIN:
            return Response(
                {"error": "You do not have permission to change medicine status."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            medicine = Medicine.objects.get(
                id=medicine_id,
                retailer=user.retailer,
            )

        except Medicine.DoesNotExist:
            return Response(
                {"error": "Medicine not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        is_active = request.data.get("is_active")

        if not isinstance(is_active, bool):
            return Response(
                {"error": "is_active must be true or false."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        old_status = medicine.is_active

        medicine.is_active = is_active
        medicine.save()

        create_audit_log(
            module=AuditLog.Module.MEDICINES,
            user=user,
            action=AuditLog.Action.UPDATE,
            object_id=medicine.id,
            object_name=medicine.name,
            retailer=medicine.retailer,
            branch=user.branch,
            old_values={"is_active": old_status},
            new_values={"is_active": medicine.is_active},
            description=(
                "Medicine activated."
                if is_active
                else "Medicine deactivated."
            ),
        )

        return Response(
            {
                "message": (
                    "Medicine activated successfully."
                    if is_active
                    else "Medicine deactivated successfully."
                ),
                "is_active": medicine.is_active,
            },
            status=status.HTTP_200_OK,
        )
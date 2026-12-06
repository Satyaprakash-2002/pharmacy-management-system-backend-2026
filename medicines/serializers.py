
from rest_framework import serializers
from .models import (
    MedicineCategory,
    Manufacturer,
    Medicine,
)


# -----------------------------------------------------------#
# Medicine Category Serializer
# -----------------------------------------------------------#

class MedicineCategorySerializer(serializers.ModelSerializer):

    class Meta:
        model = MedicineCategory
        fields = [
            "id",
            "retailer",
            "name",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "retailer",
            "created_at",
            "updated_at",
        ]

    def validate_name(self, value):

        request = self.context.get("request")

        if not request or not request.user.retailer:
            raise serializers.ValidationError(
                "Your account is not linked to a retailer."
            )

        retailer = request.user.retailer

        queryset = MedicineCategory.objects.filter(
            retailer=retailer,
            name__iexact=value.strip(),
        )

        if self.instance:
            queryset = queryset.exclude(id=self.instance.id)

        if queryset.exists():
            raise serializers.ValidationError(
                "This category already exists for your retailer."
            )

        return value.strip()


# -----------------------------------------------------------#
# Manufacturer Serializer
# -----------------------------------------------------------#

class ManufacturerSerializer(serializers.ModelSerializer):

    class Meta:
        model = Manufacturer
        fields = [
            "id",
            "retailer",
            "name",
            "contact_person",
            "phone",
            "email",
            "address",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "retailer",
            "created_at",
            "updated_at",
        ]

    def validate_name(self, value):

        request = self.context.get("request")

        if not request or not request.user.retailer:
            raise serializers.ValidationError(
                "Your account is not linked to a retailer."
            )

        queryset = Manufacturer.objects.filter(
            retailer=request.user.retailer,
            name__iexact=value.strip(),
        )

        if self.instance:
            queryset = queryset.exclude(id=self.instance.id)

        if queryset.exists():
            raise serializers.ValidationError(
                "This manufacturer already exists for your retailer."
            )

        return value.strip()



# -----------------------------------------------------------#
# Medicine Serializer
# -----------------------------------------------------------#

class MedicineSerializer(serializers.ModelSerializer):

    class Meta:
        model = Medicine
        fields = [
            "id",
            "retailer",
            "name",
            "generic_name",
            "category",
            "manufacturer",
            "unit",
            "composition",
            "strength",
            "dosage_form",
            "barcode",
            "hsn_code",
            "gst_percentage",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "retailer",
            "created_at",
            "updated_at",
        ]

    def get_retailer(self):

        request = self.context.get("request")

        if not request or not request.user.retailer:
            raise serializers.ValidationError(
                "Your account is not linked to a retailer."
            )

        return request.user.retailer

    def validate_name(self, value):
        return value.strip()

    def validate_category(self, value):

        retailer = self.get_retailer()

        if value.retailer_id != retailer.id:
            raise serializers.ValidationError(
                "You cannot select a category from another retailer."
            )

        return value

    def validate_manufacturer(self, value):

        if value is None:
            return value

        retailer = self.get_retailer()

        if value.retailer_id != retailer.id:
            raise serializers.ValidationError(
                "You cannot select a manufacturer from another retailer."
            )

        return value

    def validate_barcode(self, value):

        if not value:
            return value

        retailer = self.get_retailer()

        queryset = Medicine.objects.filter(
            retailer=retailer,
            barcode=value,
        )

        if self.instance:
            queryset = queryset.exclude(id=self.instance.id)

        if queryset.exists():
            raise serializers.ValidationError(
                "This barcode already exists for your retailer."
            )

        return value

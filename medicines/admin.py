from django.contrib import admin
from .models import MedicineCategory, Manufacturer, Medicine


admin.site.register(MedicineCategory)
admin.site.register(Manufacturer)
admin.site.register(Medicine)
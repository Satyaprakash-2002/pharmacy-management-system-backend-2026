# from django.contrib import admin

# from .models import (
#     AccountAuditLog,
#     RetailerAuditLog,
#     BranchAuditLog,
#     SubscriptionAuditLog,
#     NotificationAuditLog,
# )


# admin.site.register(AccountAuditLog)
# admin.site.register(RetailerAuditLog)
# admin.site.register(BranchAuditLog)
# admin.site.register(SubscriptionAuditLog)
# admin.site.register(NotificationAuditLog)

from django.contrib import admin
from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "module",
        "action",
        "object_id",
        "object_name",
        "user",
        "retailer",
        "branch",
        "created_at",
    )

    list_filter = (
        "module",
        "action",
        "created_at",
    )

    search_fields = (
        "object_id",
        "object_name",
        "description",
    )

    readonly_fields = (
        "created_at",
    )

from django.conf import settings
from django.db import models


class AuditLog(models.Model):

    class Module(models.TextChoices):
        ACCOUNTS = "ACCOUNTS", "Accounts"
        RETAILERS = "RETAILERS", "Retailers"
        BRANCHES = "BRANCHES", "Branches"
        SUBSCRIPTIONS = "SUBSCRIPTIONS", "Subscriptions"
        PAYMENTS = "PAYMENTS", "Payments"
        NOTIFICATIONS = "NOTIFICATIONS", "Notifications"
        MEDICINES = "MEDICINES", "Medicines"
        INVENTORY = "INVENTORY", "Inventory"
        SALES = "SALES", "Sales"
        PURCHASES = "PURCHASES", "Purchases"

    class Action(models.TextChoices):
        CREATE = "CREATE", "Created"
        UPDATE = "UPDATE", "Updated"
        DELETE = "DELETE", "Deleted"
        ACTIVATE = "ACTIVATE", "Activated"
        DEACTIVATE = "DEACTIVATE", "Deactivated"
        SEND = "SEND", "Sent"
        READ = "READ", "Read"
        FAILED = "FAILED", "Failed"
        PASSWORD_SETUP = "PASSWORD_SETUP", "Password Setup"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    retailer = models.ForeignKey(
        "retailers.Retailer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    module = models.CharField(
        max_length=30,
        choices=Module.choices,
    )

    action = models.CharField(
        max_length=20,
        choices=Action.choices,
    )

    object_id = models.CharField(max_length=64)
    object_name = models.CharField(max_length=255, blank=True)

    old_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)

    description = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Audit Log"
        verbose_name_plural = "Audit Logs"

    def __str__(self):
        return f"{self.module} - {self.action} - {self.object_id}"

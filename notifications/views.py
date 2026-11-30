
# Django REST Framework Imports
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

# Django Imports
from django.shortcuts import get_object_or_404

# Local App Imports
from accounts.permissions import IsPlatformOwner
from audit_logs.models import AuditLog
from audit_logs.services import create_audit_log
from .models import Notification


# -----------------------------------------------------------#
# Get All Notifications API
# -----------------------------------------------------------#
class NotificationListAPIView(APIView):

    permission_classes = [IsPlatformOwner]

    def get(self, request):

        notifications = Notification.objects.filter(
            recipient=request.user
        ).order_by("-created_at")

        data = []

        for notification in notifications:
            data.append({
                "id": notification.id,
                "title": notification.title,
                "message": notification.message,
                "notification_type": notification.notification_type,
                "is_read": notification.is_read,
                "created_at": notification.created_at,
            })

        return Response({
            "success": True,
            "count": len(data),
            "notifications": data,
        }, status=status.HTTP_200_OK)


# -----------------------------------------------------------#
# Get Unread Notification Count API
# -----------------------------------------------------------#
class UnreadNotificationCountAPIView(APIView):

    permission_classes = [IsPlatformOwner]

    def get(self, request):

        unread_count = Notification.objects.filter(
            recipient=request.user,
            is_read=False
        ).count()

        return Response({
            "success": True,
            "unread_count": unread_count,
        }, status=status.HTTP_200_OK)


# -----------------------------------------------------------#
# Mark Single Notification as Read API
# -----------------------------------------------------------#
class MarkNotificationAsReadAPIView(APIView):

    permission_classes = [IsPlatformOwner]

    def patch(self, request, notification_id):

        notification = get_object_or_404(
            Notification,
            id=notification_id,
            recipient=request.user
        )

        old_is_read = notification.is_read
        notification.is_read = True
        notification.save(update_fields=["is_read"])

        if not old_is_read:

            create_audit_log(
                module=AuditLog.Module.NOTIFICATIONS,
                user=request.user,
                action=AuditLog.Action.READ,
                object_id=notification.id,
                object_name=notification.title,
                old_values={
                    "is_read": old_is_read,
                },
                new_values={
                    "is_read": notification.is_read,
                },
                description="Notification marked as read.",
            )

        return Response({
            "success": True,
            "message": "Notification marked as read.",
            "notification_id": notification.id,
            "is_read": notification.is_read,
        }, status=status.HTTP_200_OK)


# -----------------------------------------------------------#
# Mark All Notifications as Read API
# -----------------------------------------------------------#
class MarkAllNotificationsAsReadAPIView(APIView):

    permission_classes = [IsPlatformOwner]

    def patch(self, request):

        unread_notifications = Notification.objects.filter(
            recipient=request.user,
            is_read=False
        )

        notifications = list(unread_notifications)

        updated_count = unread_notifications.update(is_read=True)

        for notification in notifications:

            create_audit_log(
                module=AuditLog.Module.NOTIFICATIONS,
                user=request.user,
                action=AuditLog.Action.READ,
                object_id=notification.id,
                object_name=notification.title,
                old_values={
                    "is_read": False,
                },
                new_values={
                    "is_read": True,
                },
                description="Notification marked as read.",
            )

        return Response({
            "success": True,
            "message": "All notifications marked as read.",
            "updated_count": updated_count,
        }, status=status.HTTP_200_OK)

import hashlib
import json

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import OpenApiParameter, extend_schema

from notifications.models import Notification
from notifications.serializers import NotificationCreateSerializer, NotificationPageSerializer, NotificationSerializer
from tenants.permissions import TenantContextPermission


class NotificationListCreateView(APIView):
    permission_classes = (IsAuthenticated, TenantContextPermission)

    @extend_schema(
        operation_id="notification_list",
        parameters=[
            OpenApiParameter("X-Tenant-ID", str, OpenApiParameter.HEADER),
            OpenApiParameter("status", str, OpenApiParameter.QUERY),
            OpenApiParameter("page", int, OpenApiParameter.QUERY),
        ],
        responses=NotificationPageSerializer,
    )
    def get(self, request):
        notifications = Notification.objects.filter(tenant=request.tenant)
        status_filter = request.query_params.get("status")
        if status_filter:
            notifications = notifications.filter(status=status_filter)
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(notifications, request, view=self)
        return paginator.get_paginated_response(NotificationSerializer(page, many=True).data)

    @extend_schema(
        operation_id="notification_create",
        parameters=[
            OpenApiParameter("X-Tenant-ID", str, OpenApiParameter.HEADER),
            OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True),
        ],
        request=NotificationCreateSerializer,
        responses={200: NotificationSerializer, 201: NotificationSerializer, 400: None, 409: None},
    )
    def post(self, request):
        serializer = NotificationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        idempotency_key = request.headers.get("Idempotency-Key", "").strip()
        if not idempotency_key:
            raise ValidationError({"Idempotency-Key": "This header is required."})
        if len(idempotency_key) > 255:
            raise ValidationError({"Idempotency-Key": "Must be 255 characters or fewer."})

        payload = serializer.validated_data
        request_hash = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        try:
            with transaction.atomic():
                notification = Notification.objects.create(
                    tenant=request.tenant,
                    **payload,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                )
        except IntegrityError:
            notification = Notification.objects.filter(
                tenant=request.tenant,
                idempotency_key=idempotency_key,
            ).first()
            if notification is None:
                raise
            if notification.request_hash != request_hash:
                return Response(
                    {"detail": "This idempotency key was already used with a different request."},
                    status=status.HTTP_409_CONFLICT,
                )
            return Response(NotificationSerializer(notification).data, status=status.HTTP_200_OK)

        return Response(NotificationSerializer(notification).data, status=status.HTTP_201_CREATED)


class NotificationDetailView(APIView):
    permission_classes = (IsAuthenticated, TenantContextPermission)

    @extend_schema(
        operation_id="notification_retrieve",
        parameters=[OpenApiParameter("X-Tenant-ID", str, OpenApiParameter.HEADER)],
        responses=NotificationSerializer,
    )
    def get(self, request, notification_id):
        notification = get_object_or_404(Notification, pk=notification_id, tenant=request.tenant)
        return Response(NotificationSerializer(notification).data)

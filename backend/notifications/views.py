import hashlib
import json
import logging
from math import ceil

import redis
from django.conf import settings
from django.db import IntegrityError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import OpenApiParameter, extend_schema

from notifications.cache import get_notification_summary
from notifications.models import Notification
from notifications.rate_limit import consume_notification_create_token
from notifications.serializers import (
    NotificationCreateSerializer,
    NotificationPageSerializer,
    NotificationSerializer,
    NotificationSummarySerializer,
)
from notifications.services import create_notification_with_outbox
from observability.metrics import NOTIFICATIONS_CREATED_TOTAL
from tenants.permissions import TenantContextPermission

logger = logging.getLogger(__name__)


class NotificationSummaryView(APIView):
    permission_classes = (IsAuthenticated, TenantContextPermission)

    @extend_schema(
        operation_id="notification_summary",
        parameters=[OpenApiParameter("X-Tenant-ID", str, OpenApiParameter.HEADER)],
        responses={200: NotificationSummarySerializer},
    )
    def get(self, request):
        return Response(get_notification_summary(request.tenant.pk))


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
        tenant_id = request.tenant.pk
        try:
            rate = consume_notification_create_token(tenant_id)
        except (redis.RedisError, OSError):
            NOTIFICATIONS_CREATED_TOTAL.labels(outcome="unavailable").inc()
            logger.exception("Notification rate limiter unavailable; rejecting create request")
            return Response(
                {"detail": "Notification creation is temporarily unavailable. Please retry shortly."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
                headers={"Retry-After": str(max(ceil(settings.REDIS_SOCKET_TIMEOUT), 1))},
            )

        rate_headers = {
            "X-RateLimit-Limit": str(rate["limit"]),
            "X-RateLimit-Remaining": str(rate["remaining"]),
        }
        if not rate["allowed"]:
            NOTIFICATIONS_CREATED_TOTAL.labels(outcome="rate_limited").inc()
            rate_headers["Retry-After"] = str(rate["retry_after"])
            return Response(
                {"detail": "Notification creation rate limit exceeded for this tenant."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers=rate_headers,
            )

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
            notification = create_notification_with_outbox(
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
                NOTIFICATIONS_CREATED_TOTAL.labels(outcome="conflict").inc()
                return Response(
                    {"detail": "This idempotency key was already used with a different request."},
                    status=status.HTTP_409_CONFLICT,
                    headers=rate_headers,
                )
            NOTIFICATIONS_CREATED_TOTAL.labels(outcome="idempotent_replay").inc()
            return Response(
                NotificationSerializer(notification).data,
                status=status.HTTP_200_OK,
                headers=rate_headers,
            )

        NOTIFICATIONS_CREATED_TOTAL.labels(outcome="created").inc()
        return Response(
            NotificationSerializer(notification).data,
            status=status.HTTP_201_CREATED,
            headers=rate_headers,
        )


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

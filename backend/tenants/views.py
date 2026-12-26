from django.shortcuts import render

# Create your views here.
from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from accounts.permissions import JWTOnly
from tenants.models import Membership, Tenant
from tenants.serializers import TenantSerializer


@extend_schema(auth=[{"jwtAuth": []}])
class TenantListCreateView(APIView):
    permission_classes = (IsAuthenticated, JWTOnly)

    @extend_schema(responses=TenantSerializer(many=True))
    def get(self, request):
        tenants = Tenant.objects.filter(memberships__user=request.user).distinct()
        return Response(TenantSerializer(tenants, many=True).data)

    @extend_schema(request=TenantSerializer, responses={201: TenantSerializer})
    def post(self, request):
        serializer = TenantSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            tenant = serializer.save()
            Membership.objects.create(tenant=tenant, user=request.user, role=Membership.Role.OWNER)
        return Response(TenantSerializer(tenant).data, status=status.HTTP_201_CREATED)

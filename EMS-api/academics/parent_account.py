"""
The parent's own contact details and message choices (item 12g).

GET   /api/academics/my-contact/
PATCH /api/academics/my-contact/  {phone_number?, notify_email?, notify_whatsapp?}

The phone number is the WhatsApp number on the parent's guardian profile.
Name and password changes use the account endpoints (``/api/auth/me/``,
``/api/auth/password/change/``).
"""

from __future__ import annotations

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import Guardian
from memberships.permissions import IsParent


class MyContactSerializer(serializers.Serializer):
    phone_number = serializers.CharField(max_length=30, allow_blank=True, required=False, trim_whitespace=True)
    notify_email = serializers.BooleanField(required=False)
    notify_whatsapp = serializers.BooleanField(required=False)

    def validate_phone_number(self, value):
        if not value:
            return ''
        from communications.exceptions import PermanentNotificationError
        from communications.whatsapp_service import normalize_phone_e164

        try:
            normalize_phone_e164(value)
        except PermanentNotificationError:
            raise serializers.ValidationError(
                'Enter a phone number like 0803 123 4567 or +234 803 123 4567.'
            )
        return value


def _payload(guardian):
    return {
        'phone_number': guardian.phone_number,
        'notify_email': guardian.notify_email,
        'notify_whatsapp': guardian.notify_whatsapp,
    }


class MyContactView(APIView):
    permission_classes = [IsParent]

    def _guardian(self, request):
        guardian = Guardian.objects.filter(user=request.user).first()
        if guardian is None:
            guardian = Guardian.objects.create(
                user=request.user,
                full_name=request.user.get_full_name(),
            )
        return guardian

    def get(self, request, *args, **kwargs):
        return Response(_payload(self._guardian(request)))

    def patch(self, request, *args, **kwargs):
        serializer = MyContactSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        guardian = self._guardian(request)
        fields = []
        for key, value in serializer.validated_data.items():
            setattr(guardian, key, value)
            fields.append(key)
        if fields:
            guardian.save(update_fields=fields)
        return Response(_payload(guardian))

"""
School profile: contact details, motto, logo and principal's signature.

``state`` and ``listed_by_name`` are not stored on ``SchoolProfile``: they live
on the school's ``Tenant`` (public schema), where kowe.app's name search reads
them (EMS-School-Name-Search-Playbook.md, D5). They are not printed, so
changing them does not regenerate report cards.

GET    /api/academics/school-profile/                 any active member
PATCH  /api/academics/school-profile/                 admin (text fields)
GET    /api/academics/school-profile/logo/            any active member (image bytes)
PUT    /api/academics/school-profile/logo/            admin, multipart ``file``
DELETE /api/academics/school-profile/logo/            admin
(same three for ``signature``; its GET is admin-only)

Uploads must be PNG or JPEG, at most 1 MB. They are decoded with Pillow,
shrunk to fit and re-encoded, so what is stored is always a clean image
(no metadata, no other content smuggled after the image data).

The image bytes live in object storage under ``{schema}/branding/`` (see
``documents.storage``); ``SchoolProfile`` keeps only the keys. A new
upload gets a new key and the old object is deleted after commit.
PDFs read the images through ``branding_context()``, which caches the
data URIs so rendering doesn't call storage every time.
"""

from __future__ import annotations

import base64
import io
import logging
import uuid

from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection, transaction
from django.http import HttpResponse
from django.utils import timezone
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import SchoolProfile
from documents import storage
from documents.services import regenerate_current_term_report_cards
from memberships.permissions import IsSchoolAdmin, IsSchoolMember

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 1024 * 1024
# Checked before decoding: a tiny file can declare a huge picture, and decoding
# costs about 4 bytes a pixel (QA finding S-5).
MAX_PIXELS = 25_000_000
ALLOWED_FORMATS = {'PNG': 'image/png', 'JPEG': 'image/jpeg'}
# Longest side after resizing. Report cards print the logo at ~25 mm and the
# signature at ~45 mm wide, so this is plenty for print.
MAX_SIDE = {'logo': 600, 'signature': 900}
IMAGE_KINDS = ('logo', 'signature')
EXTENSIONS = {'image/png': 'png', 'image/jpeg': 'jpg'}
# Profile fields printed on report cards (and receipts/transcripts).
# Changing one regenerates the current term's stored report cards.
PRINTED_FIELDS = ('address', 'phone', 'email', 'motto', 'principal_name', 'principal_title')
BRANDING_CACHE_SECONDS = 24 * 60 * 60


class ImageUploadError(ValueError):
    pass


def clean_image(raw: bytes, kind: str) -> tuple[bytes, str]:
    """Validate and re-encode an uploaded image. Returns (bytes, content type)."""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ImageUploadError('The image must be 1 MB or smaller.')
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = probe.format
            if probe.width * probe.height > MAX_PIXELS:
                raise ImageUploadError('The image is too large. Use one under 25 megapixels.')
            probe.verify()
        if fmt not in ALLOWED_FORMATS:
            raise ImageUploadError('Upload a PNG or JPEG image.')
        image = Image.open(io.BytesIO(raw))
        image.load()
    except Image.DecompressionBombError as exc:
        raise ImageUploadError('The image is too large. Use one under 25 megapixels.') from exc
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ImageUploadError('That file is not a readable PNG or JPEG image.') from exc
    if image.width < 16 or image.height < 16:
        raise ImageUploadError('The image is too small.')

    image.thumbnail((MAX_SIDE[kind], MAX_SIDE[kind]))
    out = io.BytesIO()
    if fmt == 'PNG':
        if image.mode not in ('RGB', 'RGBA', 'L', 'LA'):
            image = image.convert('RGBA')
        image.save(out, format='PNG', optimize=True)
    else:
        image.convert('RGB').save(out, format='JPEG', quality=88, optimize=True)
    return out.getvalue(), ALLOWED_FORMATS[fmt]


def school_name() -> str:
    from assessment.report_cards import _school_name

    return _school_name()


def _data_uri(blob, content_type: str) -> str | None:
    if not blob:
        return None
    return f'data:{content_type};base64,{base64.b64encode(bytes(blob)).decode("ascii")}'


def _image_data_uri(profile: SchoolProfile, kind: str) -> str | None:
    """The stored image as a data URI, cached for a day.

    The cache key includes the object key and upload time, so a new upload
    is never served from a stale entry. If storage fails, the error is
    logged (reaches PostHog) and None is returned: the PDF still renders,
    just without that image.
    """
    key = getattr(profile, f'{kind}_key')
    if not key:
        return None
    updated_at = getattr(profile, f'{kind}_updated_at')
    stamp = updated_at.timestamp() if updated_at else 0
    cache_key = f'branding:{connection.schema_name}:{key}:{stamp}'
    uri = cache.get(cache_key)
    if uri is None:
        try:
            blob = storage.read_bytes(key)
        except Exception:
            logger.exception('Could not read school %s %r from storage', kind, key)
            return None
        uri = _data_uri(blob, getattr(profile, f'{kind}_content_type'))
        if uri:
            cache.set(cache_key, uri, BRANDING_CACHE_SECONDS)
    return uri


def _delete_after_commit(key: str) -> None:
    """Delete a replaced/removed image once the profile change is committed."""
    if not key:
        return

    def _delete():
        try:
            storage.delete(key)
        except Exception:
            # An orphaned image only costs storage; never fail the request.
            logger.exception('Could not delete old school image %r', key)

    transaction.on_commit(_delete)


def _regenerate_report_cards_after_commit() -> None:
    transaction.on_commit(regenerate_current_term_report_cards, robust=True)


def branding_context() -> dict:
    """
    School details for PDFs and emails, safe to call from any school schema
    (including Celery tasks). Images come back as data URIs so WeasyPrint
    never fetches anything over the network.
    """
    profile = SchoolProfile.objects.filter(pk=SchoolProfile.SINGLETON_KEY).first()
    if profile is None:
        return {
            'school_name': school_name(),
            'school_address': '',
            'school_phone': '',
            'school_email': '',
            'school_motto': '',
            'principal_name': '',
            'principal_title': 'Principal',
            'logo_data_uri': None,
            'signature_data_uri': None,
        }
    return {
        'school_name': school_name(),
        'school_address': profile.address,
        'school_phone': profile.phone,
        'school_email': profile.email,
        'school_motto': profile.motto,
        'principal_name': profile.principal_name,
        'principal_title': profile.principal_title or 'Principal',
        'logo_data_uri': _image_data_uri(profile, 'logo'),
        'signature_data_uri': _image_data_uri(profile, 'signature'),
    }


class SchoolProfileSerializer(serializers.ModelSerializer):
    school_name = serializers.SerializerMethodField()
    has_logo = serializers.SerializerMethodField()
    has_signature = serializers.SerializerMethodField()
    # On the school's Tenant, not SchoolProfile (see the module docstring).
    # write_only here; to_representation adds them from the tenant.
    state = serializers.CharField(max_length=40, required=False, allow_blank=True, write_only=True)
    listed_by_name = serializers.BooleanField(required=False, write_only=True)
    TENANT_FIELDS = ('state', 'listed_by_name')

    class Meta:
        model = SchoolProfile
        fields = (
            'school_name',
            'state',
            'listed_by_name',
            'address',
            'phone',
            'email',
            'motto',
            'principal_name',
            'principal_title',
            'has_logo',
            'logo_updated_at',
            'has_signature',
            'signature_updated_at',
            'updated_at',
        )
        read_only_fields = (
            'school_name',
            'has_logo',
            'logo_updated_at',
            'has_signature',
            'signature_updated_at',
            'updated_at',
        )

    def get_school_name(self, obj):
        return school_name()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        tenant = connection.tenant
        data['state'] = getattr(tenant, 'state', '')
        data['listed_by_name'] = getattr(tenant, 'listed_by_name', True)
        return data

    def validate_state(self, value):
        from platform_admin.services import clean_state

        try:
            return clean_state(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict['state']) from exc

    def update(self, instance, validated_data):
        from platform_admin.models import Tenant

        tenant_fields = {
            key: validated_data.pop(key) for key in self.TENANT_FIELDS if key in validated_data
        }
        if tenant_fields:
            tenant = connection.tenant
            Tenant.objects.filter(pk=tenant.pk).update(**tenant_fields)
            for key, value in tenant_fields.items():
                setattr(tenant, key, value)
        return super().update(instance, validated_data)

    def get_has_logo(self, obj):
        return bool(obj.logo_key)

    def get_has_signature(self, obj):
        return bool(obj.signature_key)

    def validate(self, attrs):
        for key, value in attrs.items():
            if isinstance(value, str):
                attrs[key] = value.strip()
        return attrs


class SchoolProfileView(APIView):
    def get_permissions(self):
        if self.request.method == 'GET':
            return [IsSchoolMember()]
        return [IsSchoolAdmin()]

    def get(self, request):
        return Response(SchoolProfileSerializer(SchoolProfile.load()).data)

    def patch(self, request):
        profile = SchoolProfile.load()
        before = {field: getattr(profile, field) for field in PRINTED_FIELDS}
        serializer = SchoolProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(updated_by=request.user)
        if any(getattr(profile, field) != value for field, value in before.items()):
            _regenerate_report_cards_after_commit()
        return Response(serializer.data)


class SchoolProfileImageView(APIView):
    """GET / PUT / DELETE one image (``kind`` is logo or signature)."""

    parser_classes = [MultiPartParser, FormParser]
    kind = 'logo'

    def get_permissions(self):
        # Anyone at the school may see the crest; the signature image is only
        # for admins (it is printed on report cards, never handed out raw).
        if self.request.method == 'GET' and self.kind == 'logo':
            return [IsSchoolMember()]
        return [IsSchoolAdmin()]

    def get(self, request):
        profile = SchoolProfile.load()
        key = getattr(profile, f'{self.kind}_key')
        blob = None
        if key:
            try:
                blob = storage.read_bytes(key)
            except Exception:
                logger.exception('Could not read school %s %r from storage', self.kind, key)
        if not blob:
            return Response({'detail': f'No {self.kind} uploaded.'}, status=status.HTTP_404_NOT_FOUND)
        response = HttpResponse(blob, content_type=getattr(profile, f'{self.kind}_content_type'))
        response['Cache-Control'] = 'private, max-age=300'
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    def put(self, request):
        upload = request.FILES.get('file')
        if upload is None:
            return Response({'file': ['Choose an image to upload.']}, status=status.HTTP_400_BAD_REQUEST)
        if upload.size > MAX_UPLOAD_BYTES:
            return Response({'file': ['The image must be 1 MB or smaller.']}, status=status.HTTP_400_BAD_REQUEST)
        try:
            data, content_type = clean_image(upload.read(), self.kind)
        except ImageUploadError as exc:
            return Response({'file': [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)
        key = storage.save_bytes(
            storage.tenant_key('branding', f'{self.kind}-{uuid.uuid4().hex}.{EXTENSIONS[content_type]}'),
            data,
            content_type,
        )
        profile = SchoolProfile.load()
        previous = getattr(profile, f'{self.kind}_key')
        setattr(profile, f'{self.kind}_key', key)
        setattr(profile, f'{self.kind}_content_type', content_type)
        setattr(profile, f'{self.kind}_updated_at', timezone.now())
        profile.updated_by = request.user
        try:
            profile.save()
        except Exception:
            storage.delete(key)
            raise
        _delete_after_commit(previous)
        _regenerate_report_cards_after_commit()
        return Response(SchoolProfileSerializer(profile).data)

    post = put

    def delete(self, request):
        profile = SchoolProfile.load()
        previous = getattr(profile, f'{self.kind}_key')
        setattr(profile, f'{self.kind}_key', '')
        setattr(profile, f'{self.kind}_content_type', '')
        setattr(profile, f'{self.kind}_updated_at', None)
        profile.updated_by = request.user
        profile.save()
        if previous:
            _delete_after_commit(previous)
            _regenerate_report_cards_after_commit()
        return Response(SchoolProfileSerializer(profile).data)


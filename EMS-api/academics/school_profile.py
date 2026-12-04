"""
School profile: contact details, motto, logo and principal's signature.

GET    /api/academics/school-profile/                 any active member
PATCH  /api/academics/school-profile/                 admin (text fields)
GET    /api/academics/school-profile/logo/            any active member (image bytes)
PUT    /api/academics/school-profile/logo/            admin, multipart ``file``
DELETE /api/academics/school-profile/logo/            admin
(same three for ``signature``; its GET is admin-only)

Uploads must be PNG or JPEG, at most 1 MB. They are decoded with Pillow,
shrunk to fit and re-encoded, so what is stored is always a clean image
(no metadata, no other content smuggled after the image data).
"""

from __future__ import annotations

import base64
import io

from django.http import HttpResponse
from django.utils import timezone
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import SchoolProfile
from memberships.permissions import IsSchoolAdmin, IsSchoolMember

MAX_UPLOAD_BYTES = 1024 * 1024
ALLOWED_FORMATS = {'PNG': 'image/png', 'JPEG': 'image/jpeg'}
# Longest side after resizing. Report cards print the logo at ~25 mm and the
# signature at ~45 mm wide, so this is plenty for print.
MAX_SIDE = {'logo': 600, 'signature': 900}
IMAGE_KINDS = ('logo', 'signature')


class ImageUploadError(ValueError):
    pass


def clean_image(raw: bytes, kind: str) -> tuple[bytes, str]:
    """Validate and re-encode an uploaded image. Returns (bytes, content type)."""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ImageUploadError('The image must be 1 MB or smaller.')
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in ALLOWED_FORMATS:
            raise ImageUploadError('Upload a PNG or JPEG image.')
        image = Image.open(io.BytesIO(raw))
        image.load()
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
        'logo_data_uri': _data_uri(profile.logo, profile.logo_content_type),
        'signature_data_uri': _data_uri(profile.signature, profile.signature_content_type),
    }


class SchoolProfileSerializer(serializers.ModelSerializer):
    school_name = serializers.SerializerMethodField()
    has_logo = serializers.SerializerMethodField()
    has_signature = serializers.SerializerMethodField()

    class Meta:
        model = SchoolProfile
        fields = (
            'school_name',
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

    def get_has_logo(self, obj):
        return bool(obj.logo)

    def get_has_signature(self, obj):
        return bool(obj.signature)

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
        serializer = SchoolProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(updated_by=request.user)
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
        blob = getattr(profile, self.kind)
        if not blob:
            return Response({'detail': f'No {self.kind} uploaded.'}, status=status.HTTP_404_NOT_FOUND)
        response = HttpResponse(bytes(blob), content_type=getattr(profile, f'{self.kind}_content_type'))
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
        profile = SchoolProfile.load()
        setattr(profile, self.kind, data)
        setattr(profile, f'{self.kind}_content_type', content_type)
        setattr(profile, f'{self.kind}_updated_at', timezone.now())
        profile.updated_by = request.user
        profile.save()
        return Response(SchoolProfileSerializer(profile).data)

    post = put

    def delete(self, request):
        profile = SchoolProfile.load()
        setattr(profile, self.kind, None)
        setattr(profile, f'{self.kind}_content_type', '')
        setattr(profile, f'{self.kind}_updated_at', None)
        profile.updated_by = request.user
        profile.save()
        return Response(SchoolProfileSerializer(profile).data)


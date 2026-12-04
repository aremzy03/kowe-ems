"""
School grading scale (item 12b).

A band is a minimum subject total and a grade: a total of ``min_score`` or
more earns that grade, up to the next band's minimum. With no bands saved
the default WAEC-style A1–F9 scale applies.

GET /api/assessment/grading-scale/  — any member (parents see grades too)
PUT /api/assessment/grading-scale/  — school admin; ``{"bands": [...]}``
    replaces the scale; ``{"bands": []}`` goes back to the default.
"""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from assessment.models import GradeBand
from memberships.models import SchoolMembership
from memberships.permissions import IsSchoolMember, resolve_request_membership

DEFAULT_SCALE = [
    ('A1', Decimal('75'), 'Excellent'),
    ('B2', Decimal('70'), 'Very good'),
    ('B3', Decimal('65'), 'Good'),
    ('C4', Decimal('60'), 'Credit'),
    ('C5', Decimal('55'), 'Credit'),
    ('C6', Decimal('50'), 'Credit'),
    ('D7', Decimal('45'), 'Pass'),
    ('E8', Decimal('40'), 'Pass'),
    ('F9', Decimal('0'), 'Fail'),
]


def grading_scale():
    """``[(grade, min_score, remark), ...]`` highest band first."""
    bands = list(GradeBand.objects.order_by('-min_score').values_list('grade', 'min_score', 'remark'))
    return bands or list(DEFAULT_SCALE)


def grade_for(score, scale=None):
    """``(grade, remark)`` for a subject total, or ``(None, None)``."""
    if score is None:
        return None, None
    value = Decimal(str(score))
    for grade, minimum, remark in scale if scale is not None else grading_scale():
        if value >= minimum:
            return grade, remark
    return None, None


def ordinal(n):
    if n is None:
        return None
    n = int(n)
    suffix = 'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return f'{n}{suffix}'


def scale_rows(scale=None):
    """Bands with a readable range, e.g. 70–74, for pages and the report card."""
    scale = scale if scale is not None else grading_scale()
    rows = []
    upper = None
    for grade, minimum, remark in scale:
        top = '100' if upper is None else _fmt(upper - Decimal('1') if upper == upper.to_integral() else upper - Decimal('0.01'))
        rows.append({
            'grade': grade,
            'min_score': _fmt(minimum),
            'range': f'{_fmt(minimum)}–{top}',
            'remark': remark,
        })
        upper = minimum
    return rows


def _fmt(value):
    value = Decimal(str(value))
    return str(value.quantize(Decimal('1'))) if value == value.to_integral() else str(value.normalize())


class _Band(serializers.Serializer):
    grade = serializers.CharField(max_length=4, trim_whitespace=True)
    min_score = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100)
    remark = serializers.CharField(max_length=40, allow_blank=True, required=False, default='')


class GradingScaleSerializer(serializers.Serializer):
    bands = _Band(many=True, allow_empty=True)

    def validate_bands(self, bands):
        if not bands:
            return bands
        if len(bands) > 20:
            raise serializers.ValidationError('Use at most 20 grades.')
        grades = [b['grade'].upper() for b in bands]
        if len(set(grades)) != len(grades):
            raise serializers.ValidationError('Each grade can appear only once.')
        mins = [b['min_score'] for b in bands]
        if len(set(mins)) != len(mins):
            raise serializers.ValidationError('Two grades start at the same score.')
        if min(mins) != 0:
            raise serializers.ValidationError('The lowest grade must start at 0 so every score gets a grade.')
        return sorted(bands, key=lambda b: b['min_score'], reverse=True)


class GradingScaleView(APIView):
    permission_classes = [IsSchoolMember]

    def get(self, request, *args, **kwargs):
        is_default = not GradeBand.objects.exists()
        return Response({'is_default': is_default, 'bands': scale_rows()})

    def put(self, request, *args, **kwargs):
        membership = resolve_request_membership(request)
        if membership is None or membership.role != SchoolMembership.Role.ADMIN:
            return Response({'detail': 'Only a school admin can change the grading scale.'}, status=403)
        serializer = GradingScaleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            GradeBand.objects.all().delete()
            GradeBand.objects.bulk_create([
                GradeBand(grade=b['grade'].upper(), min_score=b['min_score'], remark=b.get('remark', ''))
                for b in serializer.validated_data['bands']
            ])
        from academics.models import ActivityLog

        ActivityLog.objects.create(
            action='grading_scale_changed',
            actor=request.user,
            details={'bands': len(serializer.validated_data['bands']) or 'default'},
        )
        return Response({'is_default': not GradeBand.objects.exists(), 'bands': scale_rows()})

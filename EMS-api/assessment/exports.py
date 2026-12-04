"""
CSV export of one class's term results (admin only): the broadsheet
(every component score and subject total) plus the computed average,
position, publish state and remarks, in class-position order like the
Results page.
"""

from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.exports import csv_export, export_filename
from academics.models import Arm, ClassLevel, DataExportLog, Term
from assessment.models import TermResultSummary
from assessment.services import build_broadsheet, class_missing_marks
from memberships.permissions import IsSchoolAdmin


def _decimal(value):
    return None if value is None else Decimal(value)


class ClassResultsExportView(APIView):
    """GET /api/assessment/exports/class-results/?class_level=&arm=&term="""

    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        params = request.query_params
        try:
            class_level = ClassLevel.objects.get(pk=params.get('class_level'))
            arm = Arm.objects.get(pk=params.get('arm'), class_level=class_level)
            term = Term.objects.select_related('session').get(pk=params.get('term'))
        except (ClassLevel.DoesNotExist, Arm.DoesNotExist, Term.DoesNotExist,
                ValueError, DjangoValidationError):
            return Response(
                {'detail': 'Choose a valid class, arm and term.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        sheet = build_broadsheet(class_level=class_level, arm=arm, term=term)
        columns = sheet['columns']
        summaries = {
            str(s.student_id): s
            for s in TermResultSummary.objects.filter(
                term=term, student_id__in=[r['student'] for r in sheet['rows']],
            )
        }
        missing = class_missing_marks(class_level=class_level, arm=arm, term=term)['by_student']

        header = ['Position', 'Admission number', 'Student']
        for col in columns:
            if col['kind'] == 'component':
                header.append(f"{col['subject_name']}: {col['label']} (/{col['max_score']})")
            else:
                header.append(f"{col['subject_name']}: Total")
        header += ['Average', 'Missing marks', 'Published', "Form teacher's remark", "Principal's remark"]

        rows = []
        for r in sheet['rows']:
            summary = summaries.get(r['student'])
            rows.append([
                summary.class_position if summary else None,
                r['admission_number'],
                r['student_name'],
                *[_decimal(r['cells'].get(col['key'])) for col in columns],
                summary.overall_average if summary else None,
                missing.get(r['student'], 0),
                bool(summary and summary.is_published),
                summary.teacher_remark if summary else '',
                summary.admin_remark if summary else '',
            ])
        # Ranked students first by position, then the rest by name (as on the page).
        rows.sort(key=lambda row: (row[0] is None, row[0] or 0, row[2]))

        return csv_export(
            request=request,
            kind=DataExportLog.Kind.CLASS_RESULTS,
            filename=export_filename(
                'results', class_level.name, arm.name, term.session.name, term.name, 'term',
            ),
            header=header,
            rows=rows,
            filters={
                'class_level': str(class_level.pk),
                'arm': str(arm.pk),
                'term': str(term.pk),
            },
        )

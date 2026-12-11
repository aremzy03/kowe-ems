"""
Transcripts (item 13): build, issue, verify.

A transcript is built from **published** terms only (``TermResultSummary``
with ``is_published``) and the stored subject totals (``TermResult``). It is
grouped by session, oldest first. Per subject it lists the 1st, 2nd and 3rd
term totals and the year average of the assessed terms, graded on the
school's scale. Per term it lists the overall average and class position.

Issuing freezes the built data on ``IssuedTranscript.data`` so later mark or
grading-scale changes do not alter a transcript the school has handed out.
The PDF is always rendered from that frozen copy.
"""

from __future__ import annotations

import logging
import secrets
from collections import OrderedDict
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from config import analytics
from academics.models import ActivityLog, Enrollment, Student
from assessment.grading import grade_for, grading_scale, ordinal, scale_rows
from assessment.models import IssuedTranscript, TermResult, TermResultSummary, TranscriptRequest

logger = logging.getLogger(__name__)

# Bump when transcript.html or its context changes what an issued transcript
# shows. Stored copies made with an older version are re-rendered from the
# frozen data on next download (documents.services.current_document).
TRANSCRIPT_TEMPLATE_VERSION = '1'

TERM_ORDER = ('1st', '2nd', '3rd')
# No 0/O, 1/I/L, so a code read off paper is typed back correctly.
CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
CODE_LENGTH = 8
CODE_PREFIX = 'KWE'
VERIFY_PATH = '/verify/'

NO_RESULTS_MESSAGE = (
    'This student has no published results yet, so there is nothing to put on a transcript.'
)


class TranscriptError(Exception):
    """A plain-English reason the transcript can't be built or issued."""


def _money2(value) -> str:
    return str(Decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def _mean(values: list[Decimal]) -> Decimal | None:
    if not values:
        return None
    return (sum(values) / Decimal(len(values))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _class_size(class_level_id, arm_id, term_id) -> int:
    return Enrollment.objects.filter(
        class_level_id=class_level_id,
        arm_id=arm_id,
        term_id=term_id,
        status=Enrollment.Status.ACTIVE,
    ).count()


def build_transcript_data(student: Student) -> dict[str, Any]:
    """
    Everything the transcript shows, as JSON-safe strings.

    Raises ``TranscriptError`` when the student has no published term.
    """
    summaries = list(
        TermResultSummary.objects.select_related('term', 'term__session')
        .filter(student=student, is_published=True)
        .order_by('term__start_date')
    )
    if not summaries:
        raise TranscriptError(NO_RESULTS_MESSAGE)

    term_ids = [s.term_id for s in summaries]
    enrollments = {
        e.term_id: e
        for e in Enrollment.objects.select_related('class_level', 'arm')
        .filter(student=student, term_id__in=term_ids)
        .exclude(status=Enrollment.Status.WITHDRAWN)
    }
    results = (
        TermResult.objects.select_related('subject')
        .filter(student=student, term_id__in=term_ids)
    )
    by_term: dict[Any, list[TermResult]] = {}
    for row in results:
        by_term.setdefault(row.term_id, []).append(row)

    scale = grading_scale()
    sessions: OrderedDict[Any, dict[str, Any]] = OrderedDict()
    for summary in summaries:
        term = summary.term
        session = term.session
        block = sessions.setdefault(
            session.pk,
            {'name': session.name, 'class_name': '', 'terms': [], '_subjects': {}, '_averages': []},
        )
        enrollment = enrollments.get(term.pk)
        if enrollment is not None:
            # The latest published term's class wins (a mid-year move).
            block['class_name'] = f'{enrollment.class_level.name} {enrollment.arm.name}'
        position = summary.class_position
        size = (
            _class_size(enrollment.class_level_id, enrollment.arm_id, term.pk)
            if enrollment is not None
            else 0
        )
        position_display = ''
        if position is not None:
            position_display = f'{ordinal(position)} of {size}' if size else ordinal(position)
        block['terms'].append(
            {
                'name': term.name,
                'average': _money2(summary.overall_average),
                'position': position_display,
            }
        )
        block['_averages'].append(Decimal(summary.overall_average))
        for row in by_term.get(term.pk, []):
            subject = block['_subjects'].setdefault(
                row.subject_id, {'name': row.subject.name, 'scores': {}, '_assessed': []},
            )
            if row.is_assessed:
                subject['scores'][term.name] = _money2(row.computed_score)
                subject['_assessed'].append(Decimal(row.computed_score))

    session_rows = []
    for block in sessions.values():
        subjects = []
        for subject in sorted(block['_subjects'].values(), key=lambda s: s['name']):
            average = _mean(subject['_assessed'])
            grade, remark = grade_for(average, scale) if average is not None else (None, None)
            subjects.append(
                {
                    'name': subject['name'],
                    'scores': [subject['scores'].get(t) for t in TERM_ORDER],
                    'average': _money2(average) if average is not None else None,
                    'grade': grade,
                    'remark': remark,
                }
            )
        published = {t['name'] for t in block['terms']}
        session_rows.append(
            {
                'name': block['name'],
                'class_name': block['class_name'],
                'terms': block['terms'],
                'term_names': [t for t in TERM_ORDER],
                'published_terms': [t for t in TERM_ORDER if t in published],
                'subjects': subjects,
                'average': _money2(_mean(block['_averages'])),
            }
        )

    all_enrollments = (
        Enrollment.objects.filter(student=student)
        .exclude(status=Enrollment.Status.WITHDRAWN)
        .select_related('term')
        .order_by('term__start_date')
    )
    first = all_enrollments.first()
    last = all_enrollments.last()
    names = [r['name'] for r in session_rows]
    return {
        'student': {
            'name': f'{student.first_name} {student.last_name}'.strip(),
            'last_name': student.last_name,
            'first_name': student.first_name,
            'admission_number': student.admission_number,
            'date_of_birth': student.date_of_birth.isoformat() if student.date_of_birth else '',
            'gender': student.get_gender_display() if student.gender else '',
            'admission_date': student.admission_date.isoformat() if student.admission_date else '',
            'first_term_start': first.term.start_date.isoformat() if first else '',
            'last_term_end': last.term.end_date.isoformat() if last else '',
        },
        'sessions': session_rows,
        'sessions_covered': names[0] if len(names) == 1 else f'{names[0]} – {names[-1]}',
        'grading_scale': scale_rows(scale),
    }


# ---------------------------------------------------------------------------
# Codes and verification
# ---------------------------------------------------------------------------


def new_code() -> str:
    for _ in range(20):
        code = ''.join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if not IssuedTranscript.objects.filter(code=code).exists():
            return code
    raise RuntimeError('Could not pick an unused transcript code.')


def display_code(code: str) -> str:
    """ABCD2345 → KWE-ABCD-2345"""
    return f'{CODE_PREFIX}-{code[:4]}-{code[4:]}'


def normalize_code(raw: str) -> str:
    """Accept 'kwe-abcd-2345', 'ABCD 2345' or 'abcd2345'."""
    cleaned = ''.join(ch for ch in (raw or '').upper() if ch.isalnum())
    if cleaned.startswith(CODE_PREFIX) and len(cleaned) == len(CODE_PREFIX) + CODE_LENGTH:
        cleaned = cleaned[len(CODE_PREFIX):]
    return cleaned


def verify_url(code: str) -> str:
    try:
        from communications.email_service import school_link_context

        _, origin = school_link_context()
    except Exception:
        origin = ''
    return f'{origin}{VERIFY_PATH}{display_code(code)}'


def _qr_data_uri(text: str) -> str:
    import segno

    return segno.make(text, error='m').svg_data_uri(scale=3, border=1, dark='#211F26')


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def render_transcript_pdf(
    *, data: dict[str, Any], code: str | None, issued_at=None, revoked: bool = False,
) -> bytes:
    """
    Render a transcript. ``code=None`` is an admin preview: no code, no QR,
    and a "Preview, not valid" band.
    """
    from academics.school_profile import branding_context
    from weasyprint import HTML

    url = verify_url(code) if code else ''
    context = {
        **branding_context(),
        **data,
        'code': display_code(code) if code else '',
        'verify_url': url,
        'qr_data_uri': _qr_data_uri(url) if code else None,
        'issued_at': issued_at or timezone.now(),
        'preview': code is None,
        'revoked': revoked,
    }
    html = render_to_string('assessment/transcript.html', context)
    return HTML(string=html, base_url=None).write_pdf()


def issued_transcript_pdf_bytes(issued: IssuedTranscript, *, created_by=None) -> bytes:
    """An issued transcript: the stored copy, or a render that is then stored.

    The caller must already have checked permissions. A revoked transcript
    is always rendered live with its REVOKED stamp and never stored; the
    stored copy stays as the record of what was issued. Storage errors are
    logged and never stop the PDF from being returned.
    """
    from documents import storage
    from documents.models import StoredDocument
    from documents.services import current_document, store_transcript_pdf

    if issued.revoked_at is not None:
        return render_transcript_pdf(
            data=issued.data, code=issued.code, issued_at=issued.issued_at, revoked=True,
        )
    doc = current_document(StoredDocument.Kind.TRANSCRIPT, issued.pk, TRANSCRIPT_TEMPLATE_VERSION)
    if doc is not None:
        try:
            return storage.read_bytes(doc.storage_key)
        except Exception:
            logger.exception('Could not read stored transcript %s; rendering live', doc.pk)
    pdf = render_transcript_pdf(data=issued.data, code=issued.code, issued_at=issued.issued_at)
    try:
        store_transcript_pdf(issued, pdf, created_by=created_by)
    except Exception:
        logger.exception('Could not store transcript %s', issued.pk)
    return pdf


def queue_transcript_storage(issued_id) -> None:
    """Store the issued transcript's PDF after commit, on the pdf queue."""
    from django.db import connection

    schema_name = connection.schema_name

    def _enqueue():
        from documents.tasks import store_transcript

        store_transcript.delay(str(issued_id), schema_name)

    # robust: a broker error never fails issuing; downloads fall back to a
    # render from the frozen data and store it.
    transaction.on_commit(_enqueue, robust=True)


def transcript_filename(data: dict[str, Any], code: str | None) -> str:
    adm = (data.get('student', {}).get('admission_number') or 'student').replace('/', '-')
    return f'transcript-{adm}-{display_code(code) if code else "preview"}.pdf'


# ---------------------------------------------------------------------------
# Issue, decline, revoke
# ---------------------------------------------------------------------------


def _log(action, actor, issued_or_request, **details):
    student = issued_or_request.student
    ActivityLog.objects.create(
        action=action,
        actor=actor,
        details={
            'student': f'{student.first_name} {student.last_name}'.strip(),
            'admission_number': student.admission_number,
            **details,
        },
    )


def issue_transcript(*, student: Student, actor, request_obj: TranscriptRequest | None = None):
    data = build_transcript_data(student)
    with transaction.atomic():
        if request_obj is not None:
            request_obj = TranscriptRequest.objects.select_for_update().get(pk=request_obj.pk)
            if request_obj.status != TranscriptRequest.Status.PENDING:
                raise TranscriptError('This request has already been dealt with.')
        issued = IssuedTranscript.objects.create(
            request=request_obj,
            student=student,
            code=new_code(),
            sessions_covered=data['sessions_covered'],
            data=data,
            issued_by=actor,
        )
        if request_obj is not None:
            request_obj.status = TranscriptRequest.Status.ISSUED
            request_obj.decided_by = actor
            request_obj.decided_at = timezone.now()
            request_obj.save(update_fields=['status', 'decided_by', 'decided_at'])
        queue_transcript_storage(issued.pk)
        _log(
            ActivityLog.Action.TRANSCRIPT_ISSUED, actor, issued,
            code=display_code(issued.code), sessions=issued.sessions_covered,
            purpose=request_obj.purpose if request_obj else '',
        )
        if request_obj is not None and request_obj.requested_by_id:
            transaction.on_commit(lambda: _notify(request_obj.pk, issued=True))
        analytics.capture_actor_on_commit(
            'transcript_issued',
            actor=actor,
            properties={'from_request': request_obj is not None},
        )
    return issued


def decline_request(*, request_obj: TranscriptRequest, actor, reason: str):
    with transaction.atomic():
        request_obj = TranscriptRequest.objects.select_for_update().get(pk=request_obj.pk)
        if request_obj.status != TranscriptRequest.Status.PENDING:
            raise TranscriptError('This request has already been dealt with.')
        request_obj.status = TranscriptRequest.Status.DECLINED
        request_obj.decided_by = actor
        request_obj.decided_at = timezone.now()
        request_obj.decline_reason = reason
        request_obj.save(update_fields=['status', 'decided_by', 'decided_at', 'decline_reason'])
        _log(ActivityLog.Action.TRANSCRIPT_DECLINED, actor, request_obj, reason=reason)
        if request_obj.requested_by_id:
            pk = request_obj.pk
            transaction.on_commit(lambda: _notify(pk, issued=False))
    return request_obj


def revoke_transcript(*, issued: IssuedTranscript, actor, reason: str):
    if issued.revoked_at is not None:
        raise TranscriptError('This transcript is already revoked.')
    issued.revoked_at = timezone.now()
    issued.revoked_by = actor
    issued.revoke_reason = reason
    issued.save(update_fields=['revoked_at', 'revoked_by', 'revoke_reason'])
    _log(
        ActivityLog.Action.TRANSCRIPT_REVOKED, actor, issued,
        code=display_code(issued.code), reason=reason,
    )
    return issued


def _notify(request_pk, *, issued: bool):
    """Email the parent who asked. Failures are logged, never raised."""
    import logging

    from communications.email_service import EmailNotificationService

    try:
        request_obj = TranscriptRequest.objects.select_related('requested_by').get(pk=request_pk)
        service = EmailNotificationService()
        if issued:
            service.send_transcript_issued(request_obj, request_obj.requested_by)
        else:
            service.send_transcript_declined(request_obj, request_obj.requested_by)
    except Exception:
        logging.getLogger(__name__).exception(
            'Could not queue transcript notification for request %s', request_pk,
        )

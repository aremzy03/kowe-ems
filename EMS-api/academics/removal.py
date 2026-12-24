"""
Delete a student.

With no invoice or discount the student is deleted outright. Otherwise the
law's six years for payment records apply: the student's name and admission
number stay on those records and everything else goes. Such a student is
hidden everywhere but finance (``Student.objects`` leaves them out), and
``finance.retention`` deletes the row with the last of the records.
"""

from django.db import transaction
from django.utils import timezone

from academics.models import ActivityLog, Guardian, Student
from documents.models import StoredDocument
from documents.services import delete_documents


@transaction.atomic
def remove_student(student, *, actor) -> dict:
    student = Student.objects.select_for_update().get(pk=student.pk)
    keep = student.invoices.exists() or student.fee_adjustments.exists()

    # A contact nobody signed up with, for this student only, goes too. A
    # parent's own account stays: it is theirs to delete.
    for guardian in Guardian.objects.filter(student_links__student=student, user__isnull=True):
        if not guardian.student_links.exclude(student=student).exists():
            guardian.delete()

    documents = StoredDocument.objects.filter(student=student)
    if keep:
        documents = documents.exclude(kind=StoredDocument.Kind.RECEIPT)
    delete_documents(documents)

    ActivityLog.objects.create(
        action=ActivityLog.Action.STUDENT_DELETED,
        actor=actor,
        details={'admission_number': student.admission_number, 'payment_records_kept': keep},
    )
    if not keep:
        student.delete()
        return {'payment_records_kept': False}

    for related in (
        'guardian_links', 'parent_invites', 'linking_codes', 'enrollments',
        'daily_attendance', 'attendance_audit_logs',
        'scores', 'score_audit_logs', 'term_results', 'term_result_summaries',
        'issued_transcripts', 'transcript_requests',
    ):
        getattr(student, related).all().delete()
    student.date_of_birth = None
    student.gender = ''
    student.removed_at = timezone.now()
    student.save(update_fields=['date_of_birth', 'gender', 'removed_at'])
    return {'payment_records_kept': True}

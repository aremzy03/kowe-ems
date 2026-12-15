"""
Bulk tools for the fee structures page.

``add_fee_to_classes``: one fee (name, amount, optional or not) for many
classes in a term, one FeeStructure per class.
``copy_term_fees``: every fee of one term into another.
Both add only what is missing and say what they left alone.
"""

from __future__ import annotations

from django.db import transaction

from finance.models import FeeStructure, FinanceAuditLog


def _audit(actor, fee, **extra):
    from finance.services import audit

    audit(
        FinanceAuditLog.Action.FEE_STRUCTURE_CREATED,
        actor=actor,
        amount=fee.amount,
        fee_structure=fee.pk,
        name=fee.name,
        term=fee.term_id,
        class_level=fee.class_level_id,
        **extra,
    )


@transaction.atomic
def add_fee_to_classes(*, term, class_levels, name, amount, is_optional, actor):
    """
    Returns ``{created: [class name], skipped: [message]}``. A class that
    already has a fee with this name in the term is skipped, not changed.
    """
    result = {'created': [], 'skipped': []}
    every_class = FeeStructure.objects.filter(term=term, class_level__isnull=True, name__iexact=name).first()
    if every_class is not None:
        # A fee for every class already bills these students; another would bill them twice.
        result['skipped'] = [f'{every_class.name} is already set for every class this term.']
        return result
    existing = {
        fee.class_level_id: fee
        for fee in FeeStructure.objects.order_by().select_for_update(of=('self',)).filter(
            term=term, class_level__in=class_levels, name__iexact=name,
        )
    }
    for level in sorted(class_levels, key=lambda level: (level.order, level.name)):
        fee = existing.get(level.pk)
        if fee is not None:
            result['skipped'].append(f'{level.name} already has {fee.name} (₦{fee.amount:,.2f}).')
            continue
        fee = FeeStructure.objects.create(
            term=term, class_level=level, name=name, amount=amount, is_optional=is_optional,
        )
        _audit(actor, fee, bulk=True)
        result['created'].append(level.name)
    return result


@transaction.atomic
def copy_term_fees(*, source, target, actor):
    """Copy ``source``'s fees into ``target`` where ``target`` has none of that name for that class."""
    have = {
        (fee.class_level_id, fee.name.lower())
        for fee in FeeStructure.objects.order_by().select_for_update(of=('self',)).filter(term=target)
    }
    copied = skipped = 0
    for fee in FeeStructure.objects.filter(term=source).select_related('class_level'):
        if (fee.class_level_id, fee.name.lower()) in have:
            skipped += 1
            continue
        new = FeeStructure.objects.create(
            term=target, class_level=fee.class_level, name=fee.name,
            amount=fee.amount, is_optional=fee.is_optional,
        )
        _audit(actor, new, copied_from=str(fee.pk))
        copied += 1
    return {'copied': copied, 'already_there': skipped}


def fee_coverage(term):
    """
    Which classes with students this term have no required fee.

    A class is covered by a required fee of its own or a required fee set
    for every class. An optional fee alone does not cover it: a class with
    only bus fare would bill nobody for tuition. The setup checklist, the
    to-dos and the fee structures page all use this.

    Returns ``{'in_use': [ClassLevel], 'missing': [ClassLevel]}`` in school order.
    """
    from academics.models import ClassLevel, Enrollment

    in_use = list(
        ClassLevel.objects.filter(
            enrollments__term=term, enrollments__status=Enrollment.Status.ACTIVE,
        ).distinct().order_by('order', 'name')
    )
    required = FeeStructure.objects.filter(term=term, is_optional=False)
    if required.filter(class_level__isnull=True).exists():
        return {'in_use': in_use, 'missing': []}
    covered = set(required.values_list('class_level_id', flat=True))
    return {'in_use': in_use, 'missing': [level for level in in_use if level.pk not in covered]}

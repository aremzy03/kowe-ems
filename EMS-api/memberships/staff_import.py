"""
Bulk staff import: one row per person, from a CSV/Excel file or pasted text.

``import_staff(..., dry_run=True)`` checks every row and writes nothing.
``dry_run=False`` applies the valid rows in one transaction:

- a new person gets a normal single-use invite (the same email as the Staff
  page sends). A teacher's form class and subjects ride on the invite and
  are assigned when they accept.
- a teacher already on staff gets the form class and subjects straight away,
  so the same sheet can set up teaching at the start of each term.

Columns (header names are forgiving):

  required  email, role (teacher or bursar)
  optional  name (or first_name + last_name), form_class ("JSS1 A"),
            subjects ("Mathematics: JSS1 A, JSS1 B; English: JSS2 A")

Classes are for the current term. Admins are not imported: a mistake in one
spreadsheet should not be able to create admins, so they're invited one at a
time from the Staff page.
"""

from __future__ import annotations

import re

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models.functions import Lower

from academics.models import (
    Arm,
    ClassSubjectAssignment,
    ClassTeacherAssignment,
    Subject,
    Term,
)
from academics.student_import import (
    MAX_BYTES,
    _csv_rows,
    _norm_header,
    _xlsx_cell,
    _xlsx_rows,
    is_xlsx,
)
from memberships.models import SchoolMembership, StaffInvite

User = get_user_model()

MAX_ROWS = 500
REQUIRED = ('email', 'role')

ALIASES = {
    'email': 'email', 'email_address': 'email', 'e_mail': 'email', 'mail': 'email',
    'role': 'role', 'position': 'role', 'job': 'role', 'staff_type': 'role',
    'name': 'name', 'full_name': 'name', 'staff_name': 'name', 'fullname': 'name',
    'first_name': 'first_name', 'firstname': 'first_name', 'first': 'first_name',
    'last_name': 'last_name', 'lastname': 'last_name', 'surname': 'last_name',
    'form_class': 'form_class', 'form_teacher': 'form_class', 'class_teacher': 'form_class',
    'form_teacher_of': 'form_class', 'class_teacher_of': 'form_class',
    'subjects': 'subjects', 'subject': 'subjects', 'teaches': 'subjects',
    'subject_classes': 'subjects', 'subjects_taught': 'subjects',
}

ROLES = {
    'teacher': StaffInvite.Role.TEACHER, 'teachers': StaffInvite.Role.TEACHER,
    'bursar': StaffInvite.Role.BURSAR, 'accountant': StaffInvite.Role.BURSAR,
}
ADMIN_WORDS = {'admin', 'administrator', 'school_admin', 'principal', 'proprietor'}

TEMPLATE_HEADER = ['name', 'email', 'role', 'form_class', 'subjects']
TEMPLATE_EXAMPLES = [
    ['Ada Obi', 'ada.obi@example.com', 'teacher', 'JSS1 A', 'Mathematics: JSS1 A, JSS1 B; English: JSS2 A'],
    ['Kemi Ade', 'kemi.ade@example.com', 'bursar', '', ''],
]


def template_csv() -> str:
    import csv
    import io

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(TEMPLATE_HEADER)
    writer.writerows(TEMPLATE_EXAMPLES)
    return out.getvalue()


def _key(text: str) -> str:
    """'JSS 1 A', 'jss1a' and 'JSS1-A' all compare equal."""
    return re.sub(r'[^a-z0-9]+', '', (text or '').lower())


def parse_table(data: bytes):
    """Return the rows of a CSV/.xlsx file (or pasted text) as dicts."""
    if len(data) > MAX_BYTES:
        raise ValidationError({'file': 'The file is larger than 2 MB. Split it into smaller files.'})
    if data[:4] == b'\xd0\xcf\x11\xe0':
        raise ValidationError(
            {'file': 'This is an old Excel file (.xls). In Excel use Save As → Excel Workbook (.xlsx) or CSV.'}
        )
    xlsx = is_xlsx(data)
    reader = iter(_xlsx_rows(data) if xlsx else _csv_rows(data))
    try:
        header = next(reader)
    except StopIteration:
        raise ValidationError({'file': 'The file is empty.'})
    column_map = {}
    for index, name in enumerate(header):
        field = ALIASES.get(_norm_header(_xlsx_cell(name) if xlsx else name))
        if field and field not in column_map:
            column_map[field] = index
    missing = [f for f in REQUIRED if f not in column_map]
    if missing:
        raise ValidationError(
            {'file': 'Missing columns: ' + ', '.join(missing) + '. Download the template to see the expected headers.'}
        )
    rows = []
    for line_no, values in enumerate(reader, start=2):
        if xlsx:
            values = [_xlsx_cell(v) for v in values]
        if not any((v or '').strip() for v in values):
            continue
        rows.append(
            (line_no, {f: (values[i] or '').strip() if i < len(values) else '' for f, i in column_map.items()})
        )
        if len(rows) > MAX_ROWS:
            raise ValidationError({'file': f'More than {MAX_ROWS} staff. Split the file.'})
    if not rows:
        raise ValidationError({'file': 'The file has a header but no staff.'})
    return column_map, rows


class NewSubject:
    """
    A subject the file names that the school doesn't have yet. It is created
    on import, and only if a row being imported uses it. ``pk`` is a stand-in
    so the clash checks can treat it like a real subject.
    """

    def __init__(self, name, code):
        self.name = name
        self.code = code
        self.pk = f'new:{_key(name)}'


def _subject_name(text):
    """Tidy a typed subject name: 'basic  science' → 'Basic Science'."""
    name = ' '.join(text.split())[:100]
    return name.title() if name == name.lower() else name


class _Classes:
    """Lookups for 'JSS1 A' style class names and subject names/codes."""

    def __init__(self):
        self.arms = {}
        for arm in Arm.objects.select_related('class_level'):
            self.arms[_key(arm.class_level.name) + _key(arm.name)] = arm
        self.subjects = {}
        self.codes = set()
        for subject in Subject.objects.all():
            self.subjects.setdefault(_key(subject.name), subject)
            if subject.code:
                self.subjects.setdefault(_key(subject.code), subject)
                self.codes.add(subject.code.upper())
        self.new_subjects = {}  # key → NewSubject, in the order first seen

    def arm(self, text):
        return self.arms.get(_key(text))

    def subject(self, text):
        return self.subjects.get(_key(text)) or self.new_subjects.get(_key(text))

    def near_miss(self, text):
        """An existing subject the text is probably a misspelling of."""
        import difflib

        names = {_key(s.name): s for s in [*self.subjects.values(), *self.new_subjects.values()]}
        match = difflib.get_close_matches(_key(text), list(names), n=1, cutoff=0.8)
        return names[match[0]] if match else None

    def add_subject(self, text):
        name = _subject_name(text)
        letters = re.sub(r'[^A-Za-z0-9]', '', name).upper()
        base = (letters[:3] or 'SUB')
        code, n = base, 2
        while code in self.codes:
            code, n = f'{base}{n}', n + 1
        self.codes.add(code)
        subject = NewSubject(name, code)
        self.new_subjects[_key(name)] = subject
        return subject


def _label(arm) -> str:
    return f'{arm.class_level.name} {arm.name}'


def _parse_subjects(text, classes, errors):
    """'Maths: JSS1 A, JSS1 B; English: JSS2 A' → [(subject, arm), ...]."""
    pairs = []
    for part in re.split(r'[;\n]+', text):
        part = part.strip()
        if not part:
            continue
        if ':' not in part:
            errors.append(
                f'Write subjects as "Subject: class, class", e.g. "Mathematics: JSS1 A, JSS1 B" (got "{part}").'
            )
            continue
        subject_text, class_text = part.split(':', 1)
        if not subject_text.strip():
            errors.append(f'Name the subject before the colon (got "{part}").')
            continue
        subject = classes.subject(subject_text)
        if subject is None:
            # A near-miss is almost always a typo; creating it would leave the
            # school with "Mathematic" beside "Mathematics".
            close = classes.near_miss(subject_text)
            if close is not None:
                errors.append(
                    f'Unknown subject "{subject_text.strip()}". Did you mean {close.name}? Fix the spelling, '
                    'or add it on the Academics page first if it really is a different subject.'
                )
                continue
            subject = classes.add_subject(subject_text)
        names = [c.strip() for c in class_text.split(',') if c.strip()]
        if not names:
            errors.append(f'Say which classes take {subject.name}.')
        for name in names:
            arm = classes.arm(name)
            if arm is None:
                errors.append(f'Unknown class "{name}" for {subject.name}. Use the class and arm, e.g. "JSS1 A".')
            elif (subject.pk, arm.pk) in {(s.pk, a.pk) for s, a in pairs}:
                continue
            else:
                pairs.append((subject, arm))
    return pairs


def _split_name(values):
    first = values.get('first_name', '')
    last = values.get('last_name', '')
    if not (first or last) and values.get('name'):
        parts = values['name'].split()
        first, last = parts[0], ' '.join(parts[1:])
    return first[:150], last[:150]


def _held_by_pending_invites(term, excluding_emails):
    """
    Classes promised to other people's pending invites, so two can't claim
    one. Keys are id strings, as stored in the invite's JSON.
    """
    form = {}
    subjects = {}
    for invite in StaffInvite.objects.filter(status=StaffInvite.Status.PENDING).exclude(
        pending_assignments={},
    ):
        if invite.is_expired() or invite.email.lower() in excluding_emails:
            continue
        plan = invite.pending_assignments or {}
        if plan.get('term') != str(term.pk):
            continue
        if plan.get('form_class'):
            form[plan['form_class']['arm']] = invite.email
        for item in plan.get('subjects') or []:
            subjects[(item['subject'], item['arm'])] = invite.email
    return form, subjects


def import_staff(*, data: bytes, actor, dry_run=True, skip_invalid=False):
    column_map, raw_rows = parse_table(data)
    term = Term.objects.filter(is_active=True).select_related('session').first()
    classes = _Classes()

    emails_in_file = {}
    for _line, values in raw_rows:
        email = values['email'].strip().lower()
        if email:
            emails_in_file[email] = emails_in_file.get(email, 0) + 1

    members = {
        m.user.email.lower(): m
        for m in SchoolMembership.objects.annotate(email_key=Lower('user__email'))
        .filter(email_key__in=list(emails_in_file))
        .select_related('user')
    }
    pending = {
        i.email.lower(): i
        for i in StaffInvite.objects.filter(status=StaffInvite.Status.PENDING)
        if not i.is_expired()
    }

    taken_form = {}
    taken_subjects = {}
    held_form = held_subjects = {}
    if term is not None:
        taken_form = {
            a.arm_id: a.teacher for a in ClassTeacherAssignment.objects.filter(term=term).select_related('teacher')
        }
        taken_subjects = {
            (a.subject_id, a.arm_id): a.teacher
            for a in ClassSubjectAssignment.objects.filter(term=term).select_related('teacher')
        }
        held_form, held_subjects = _held_by_pending_invites(term, set(emails_in_file))
    claimed_form = {}  # arm id → row number, within this file
    claimed_subjects = {}

    rows = []
    for line, values in raw_rows:
        errors, warnings = [], []
        email = values['email'].strip()
        first_name, last_name = _split_name(values)
        if not email:
            errors.append('Email is required.')
        else:
            try:
                validate_email(email)
            except ValidationError:
                errors.append(f'"{email}" is not a valid email address.')
            if emails_in_file.get(email.lower(), 0) > 1:
                errors.append('This email is in the file more than once.')
        email_key = email.lower()

        role_text = _norm_header(values['role'])
        role = ROLES.get(role_text)
        if not role_text:
            errors.append('Role is required: teacher or bursar.')
        elif role_text in ADMIN_WORDS:
            errors.append('Admins are invited one at a time from the Staff page.')
        elif role is None:
            errors.append(f'Unknown role "{values["role"]}". Use teacher or bursar.')

        form_text = values.get('form_class', '')
        subjects_text = values.get('subjects', '')
        form_arm = None
        subject_pairs = []
        if form_text or subjects_text:
            if role == StaffInvite.Role.BURSAR:
                errors.append('Only teachers can have a form class or subjects.')
            elif term is None:
                errors.append('There is no current term yet, so classes can\'t be assigned. Set one on the Academics page.')
            else:
                if form_text:
                    form_arm = classes.arm(form_text)
                    if form_arm is None:
                        errors.append(f'Unknown form class "{form_text}". Use the class and arm, e.g. "JSS1 A".')
                if subjects_text:
                    subject_pairs = _parse_subjects(subjects_text, classes, errors)

        member = members.get(email_key)
        action = 'invite'
        if member is not None and member.is_active:
            if member.role == SchoolMembership.Role.PARENT:
                errors.append('This email belongs to a parent at this school. Staff need their own email.')
            elif role and member.role != role:
                errors.append(
                    f'Already on staff as {member.get_role_display().lower()}. Change their role on the Staff page first.'
                )
            elif member.role == SchoolMembership.Role.TEACHER:
                action = 'assign'
            else:
                action = 'skip'
        elif email_key in pending:
            warnings.append(
                'Replaces the invite sent on '
                f'{pending[email_key].created_at:%-d %b}: they get a new link and the old one stops working.'
            )
        own_user = member.user if (member is not None and member.is_active) else None

        # Who already holds each class, and clashes within the file.
        planned_form = None
        if form_arm is not None:
            holder = taken_form.get(form_arm.pk)
            if holder is not None and holder != own_user:
                errors.append(f'{_label(form_arm)} already has a form teacher ({holder.email}).')
            elif str(form_arm.pk) in held_form:
                errors.append(f'{_label(form_arm)} is held for a pending invite to {held_form[str(form_arm.pk)]}.')
            elif form_arm.pk in claimed_form:
                errors.append(f'{_label(form_arm)} is also given as a form class on row {claimed_form[form_arm.pk]}.')
            elif holder is not None:
                warnings.append(f'Already form teacher of {_label(form_arm)}.')
            else:
                planned_form = form_arm
        planned_subjects = []
        for subject, arm in subject_pairs:
            key = (subject.pk, arm.pk)
            holder = taken_subjects.get(key)
            where = f'{subject.name} in {_label(arm)}'
            if holder is not None and holder != own_user:
                errors.append(f'{where} is already taught by {holder.email}.')
            elif (str(subject.pk), str(arm.pk)) in held_subjects:
                errors.append(f'{where} is held for a pending invite to {held_subjects[(str(subject.pk), str(arm.pk))]}.')
            elif key in claimed_subjects:
                errors.append(f'{where} is also given on row {claimed_subjects[key]}.')
            elif holder is None:
                planned_subjects.append((subject, arm))
        for subject in {s for s, _a in planned_subjects if isinstance(s, NewSubject)}:
            warnings.append(f'{subject.name} is a new subject. It will be added with the code {subject.code}.')
        if not errors:
            if planned_form is not None:
                claimed_form[planned_form.pk] = line
            for subject, arm in planned_subjects:
                claimed_subjects[(subject.pk, arm.pk)] = line

        if action == 'assign' and not errors and planned_form is None and not planned_subjects:
            action = 'skip'
        if action == 'skip' and not errors:
            warnings.append('Already on staff. Nothing to change.')

        rows.append(
            {
                'row': line,
                'name': ' '.join(p for p in (first_name, last_name) if p),
                'email': email,
                'role': role or values['role'],
                'action': 'error' if errors else action,
                'form_class': _label(planned_form) if planned_form else '',
                'subjects': [
                    {'subject': s.name, 'class_name': _label(a)} for s, a in planned_subjects
                ],
                'errors': errors,
                'warnings': warnings,
                '_plan': {
                    'first_name': first_name,
                    'last_name': last_name,
                    'role': role,
                    'member': member if action == 'assign' else None,
                    'form': planned_form,
                    'subjects': planned_subjects,
                },
            }
        )

    valid = [r for r in rows if r['action'] != 'error']
    result = {
        'columns': sorted(column_map),
        'term': {'id': str(term.pk), 'name': term.name, 'session': term.session.name} if term else None,
        'totals': {
            'rows': len(rows),
            'invite': sum(1 for r in rows if r['action'] == 'invite'),
            'assign': sum(1 for r in rows if r['action'] == 'assign'),
            'skip': sum(1 for r in rows if r['action'] == 'skip'),
            'errors': len(rows) - len(valid),
        },
        'rows': [{k: v for k, v in r.items() if k != '_plan'} for r in rows],
        # Subjects the ready rows use that the school doesn't have yet;
        # they're created by the import.
        'new_subjects': _new_subjects_used(valid),
        'applied': False,
        'invites': [],
        'email_failures': [],
    }
    if dry_run:
        return result
    if result['totals']['errors'] and not skip_invalid:
        raise ValidationError(
            {'detail': 'Fix the rows with errors, or choose to import only the valid rows.'}
        )
    if not any(r['action'] in ('invite', 'assign') for r in valid):
        raise ValidationError({'detail': 'There is nothing to import: every row is skipped or has errors.'})

    invites = []
    with transaction.atomic():
        created_subjects = {}
        for item in result['new_subjects']:
            created_subjects[item['key']] = Subject.objects.create(name=item['name'], code=item['code'])
        for row in valid:
            row['_plan']['subjects'] = [
                (created_subjects[s.pk] if isinstance(s, NewSubject) else s, a)
                for s, a in row['_plan']['subjects']
            ]
            plan = row['_plan']
            if row['action'] == 'assign':
                teacher = plan['member'].user
                if plan['form'] is not None:
                    ClassTeacherAssignment.objects.create(
                        teacher=teacher, class_level=plan['form'].class_level, arm=plan['form'], term=term,
                    )
                for subject, arm in plan['subjects']:
                    ClassSubjectAssignment.objects.create(
                        teacher=teacher, subject=subject, class_level=arm.class_level, arm=arm, term=term,
                    )
            elif row['action'] == 'invite':
                StaffInvite.objects.filter(
                    email__iexact=row['email'], status=StaffInvite.Status.PENDING,
                ).update(status=StaffInvite.Status.EXPIRED)
                pending_plan = {}
                if plan['form'] is not None or plan['subjects']:
                    pending_plan = {
                        'term': str(term.pk),
                        'form_class': (
                            {'class_level': str(plan['form'].class_level_id), 'arm': str(plan['form'].pk)}
                            if plan['form'] is not None else None
                        ),
                        'subjects': [
                            {'subject': str(s.pk), 'class_level': str(a.class_level_id), 'arm': str(a.pk)}
                            for s, a in plan['subjects']
                        ],
                    }
                invites.append(
                    StaffInvite.objects.create(
                        email=User.objects.normalize_email(row['email']),
                        role=plan['role'],
                        invited_by=actor,
                        first_name=plan['first_name'],
                        last_name=plan['last_name'],
                        pending_assignments=pending_plan,
                    )
                )
    result['applied'] = True
    result['_invites'] = invites
    return result


def _new_subjects_used(rows):
    seen = {}
    for row in rows:
        for subject, _arm in row['_plan']['subjects']:
            if isinstance(subject, NewSubject):
                seen.setdefault(subject.pk, {'key': subject.pk, 'name': subject.name, 'code': subject.code})
    return list(seen.values())


def apply_pending_assignments(invite, user):
    """
    Give a teacher who just accepted the classes their invite held.

    Returns ``(assigned, skipped)`` as readable labels. A class that someone
    else took while the invite was waiting is skipped, not an error: the
    teacher still joins, and the admin sees what's left in the activity log.
    """
    plan = invite.pending_assignments or {}
    if invite.role != StaffInvite.Role.TEACHER or not plan:
        return [], []
    term = Term.objects.filter(pk=plan.get('term')).first()
    if term is None:
        return [], ['the term these classes were for no longer exists']
    arms = {
        str(a.pk): a for a in Arm.objects.select_related('class_level').filter(
            pk__in=([plan['form_class']['arm']] if plan.get('form_class') else [])
            + [s['arm'] for s in plan.get('subjects') or []],
        )
    }
    subjects = {str(s.pk): s for s in Subject.objects.filter(pk__in=[s['subject'] for s in plan.get('subjects') or []])}
    assigned, skipped = [], []
    form = plan.get('form_class')
    if form:
        arm = arms.get(form['arm'])
        if arm is None:
            skipped.append('a form class that no longer exists')
        elif ClassTeacherAssignment.objects.filter(arm=arm, term=term).exists():
            skipped.append(f'form teacher of {_label(arm)} (taken)')
        else:
            ClassTeacherAssignment.objects.create(teacher=user, class_level=arm.class_level, arm=arm, term=term)
            assigned.append(f'form teacher of {_label(arm)}')
    for item in plan.get('subjects') or []:
        arm, subject = arms.get(item['arm']), subjects.get(item['subject'])
        if arm is None or subject is None:
            skipped.append('a subject or class that no longer exists')
            continue
        label = f'{subject.name} in {_label(arm)}'
        if ClassSubjectAssignment.objects.filter(subject=subject, arm=arm, term=term).exists():
            skipped.append(f'{label} (taken)')
            continue
        ClassSubjectAssignment.objects.create(
            teacher=user, subject=subject, class_level=arm.class_level, arm=arm, term=term,
        )
        assigned.append(label)
    return assigned, skipped


def describe_pending_assignments(invite):
    """Readable list of what a pending invite will assign."""
    plan = invite.pending_assignments or {}
    if not plan:
        return []
    arm_ids = ([plan['form_class']['arm']] if plan.get('form_class') else []) + [
        s['arm'] for s in plan.get('subjects') or []
    ]
    arms = {str(a.pk): a for a in Arm.objects.select_related('class_level').filter(pk__in=arm_ids)}
    subjects = {
        str(s.pk): s for s in Subject.objects.filter(pk__in=[s['subject'] for s in plan.get('subjects') or []])
    }
    out = []
    if plan.get('form_class') and plan['form_class']['arm'] in arms:
        out.append(f"Form teacher of {_label(arms[plan['form_class']['arm']])}")
    for item in plan.get('subjects') or []:
        if item['arm'] in arms and item['subject'] in subjects:
            out.append(f"{subjects[item['subject']].name} in {_label(arms[item['arm']])}")
    return out

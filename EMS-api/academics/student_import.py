"""
Bulk student import from CSV.

One parser serves preview and import: ``import_students(..., dry_run=True)``
validates every row and writes nothing; ``dry_run=False`` creates the valid
rows in one transaction, each with a linking code, an optional guardian
contact, and an optional enrollment into ``term``.

Columns (header names are forgiving: "Admission No", "admission_number"
and "adm no" all work):

  required  first_name, last_name, admission_number, date_of_birth, gender
  optional  admission_date (default today), guardian_name, guardian_phone,
            guardian_email, relationship (mother/father/guardian), class, arm

Dates accept YYYY-MM-DD or day-first DD/MM/YYYY (the Nigerian convention).
With ``create_missing=True`` a class or arm the school has not set up yet is
created (once, in the same transaction) instead of failing the row; the
preview lists what would be created under ``missing`` either way.
A relationship other than mother/father (aunt, uncle, grandparent...) is
saved as "guardian" with a warning.
The file can be CSV (Excel's UTF-8 BOM is handled) or an Excel workbook
(.xlsx, first sheet). In a workbook, date cells become dates, whole-number
cells lose Excel's ".0", and a 10-digit phone number Excel stored as a
number gets its leading 0 back (08031234567 → 8031234567 → 08031234567).
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from academics.models import (
    Arm,
    ClassLevel,
    Enrollment,
    Guardian,
    Student,
    StudentGuardianLink,
)

MAX_ROWS = 2000
MAX_BYTES = 2 * 1024 * 1024

REQUIRED = ('first_name', 'last_name', 'admission_number', 'date_of_birth', 'gender')
OPTIONAL = (
    'admission_date', 'guardian_name', 'guardian_phone', 'guardian_email', 'relationship',
    'class', 'arm',
)

# Normalised header → field. Normalisation: lowercase, non-alphanumerics → "_".
ALIASES = {
    'first_name': 'first_name', 'firstname': 'first_name', 'first': 'first_name',
    'given_name': 'first_name',
    'last_name': 'last_name', 'lastname': 'last_name', 'surname': 'last_name',
    'family_name': 'last_name',
    'admission_number': 'admission_number', 'admission_no': 'admission_number',
    'admission': 'admission_number', 'adm_no': 'admission_number',
    'admission_num': 'admission_number', 'reg_no': 'admission_number',
    'date_of_birth': 'date_of_birth', 'dob': 'date_of_birth', 'birth_date': 'date_of_birth',
    'birthday': 'date_of_birth',
    'gender': 'gender', 'sex': 'gender',
    'admission_date': 'admission_date', 'date_admitted': 'admission_date',
    'guardian_name': 'guardian_name', 'guardian': 'guardian_name',
    'parent_name': 'guardian_name', 'parent': 'guardian_name',
    'guardian_phone': 'guardian_phone', 'phone': 'guardian_phone',
    'parent_phone': 'guardian_phone', 'guardian_phone_number': 'guardian_phone',
    'phone_number': 'guardian_phone',
    'guardian_email': 'guardian_email', 'parent_email': 'guardian_email',
    'email': 'guardian_email', 'email_address': 'guardian_email',
    'guardian_email_address': 'guardian_email',
    'relationship': 'relationship', 'relationship_to_student': 'relationship',
    'class': 'class', 'class_level': 'class', 'level': 'class',
    'arm': 'arm', 'stream': 'arm',
}

GENDERS = {
    'm': Student.Gender.MALE, 'male': Student.Gender.MALE, 'boy': Student.Gender.MALE,
    'f': Student.Gender.FEMALE, 'female': Student.Gender.FEMALE, 'girl': Student.Gender.FEMALE,
    'other': Student.Gender.OTHER,
}
RELATIONSHIPS = {
    'mother': Guardian.Relationship.MOTHER, 'mum': Guardian.Relationship.MOTHER,
    'mom': Guardian.Relationship.MOTHER,
    'father': Guardian.Relationship.FATHER, 'dad': Guardian.Relationship.FATHER,
    'guardian': Guardian.Relationship.GUARDIAN, '': Guardian.Relationship.GUARDIAN,
}
NAME_MAX = 50  # ClassLevel.name / Arm.name max_length

TEMPLATE_HEADER = list(REQUIRED) + list(OPTIONAL)


def _norm_header(name: str) -> str:
    return re.sub(r'[^a-z0-9]+', '_', (name or '').strip().lower()).strip('_')


def _parse_date(raw: str):
    raw = (raw or '').strip()
    if not raw:
        return None
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y', '%d/%m/%y'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise ValueError(raw)


def _decode(data: bytes) -> str:
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValidationError({'file': 'Could not read the file. Save it as CSV (UTF-8).'})


XLSX_MAX_COLUMNS = 40


def _csv_rows(data: bytes):
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=',;\t')
    except csv.Error:
        dialect = csv.excel
    return csv.reader(io.StringIO(text), dialect)


def _xlsx_cell(value, field=None):
    """An Excel cell as the text the CSV path would have seen."""
    if value is None:
        return ''
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return 'yes' if value else 'no'
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int):
        text = str(value)
        # Excel drops the leading 0 of Nigerian mobile numbers typed as numbers.
        if field == 'guardian_phone' and len(text) == 10 and text[0] in '789':
            text = '0' + text
        return text
    return str(value)


def _xlsx_rows(data: bytes):
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise ValidationError(
            {'file': 'Could not read the Excel file. Save it as .xlsx or CSV and try again.'}
        )
    sheet = workbook.worksheets[0] if workbook.worksheets else None
    if sheet is None:
        raise ValidationError({'file': 'The workbook has no sheets.'})
    # Values only: formulas give their last saved result (data_only).
    return sheet.iter_rows(max_col=XLSX_MAX_COLUMNS, values_only=True)


def is_xlsx(data: bytes) -> bool:
    return data[:4] == b'PK\x03\x04'  # .xlsx is a zip file


def parse_csv(data: bytes):
    """
    Return ``(column_map, rows)`` for a CSV or .xlsx file; raise
    ValidationError for file-level problems.
    """
    if len(data) > MAX_BYTES:
        raise ValidationError({'file': 'The file is larger than 2 MB. Split it into smaller files.'})
    if data[:4] == b'\xd0\xcf\x11\xe0':  # old binary .xls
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
    field_at = {i: f for f, i in column_map.items()}
    rows = []
    for line_no, values in enumerate(reader, start=2):
        if xlsx:
            values = [_xlsx_cell(v, field_at.get(idx)) for idx, v in enumerate(values)]
        if not any((v or '').strip() for v in values):
            continue  # blank line
        rows.append(
            (line_no, {f: (values[i].strip() if i < len(values) else '') for f, i in column_map.items()})
        )
        if len(rows) > MAX_ROWS:
            raise ValidationError({'file': f'More than {MAX_ROWS} students. Split the file.'})
    if not rows:
        raise ValidationError({'file': 'The file has a header but no students.'})
    return column_map, rows


def import_students(*, data: bytes, term=None, dry_run=True, skip_invalid=False, create_missing=False):
    column_map, raw_rows = parse_csv(data)
    today = timezone.localdate()

    classes = {c.name.strip().lower(): c for c in ClassLevel.objects.all()}
    arms = {(a.class_level_id, a.name.strip().lower()): a for a in Arm.objects.all()}
    existing = {
        n.lower() for n in Student.objects.values_list('admission_number', flat=True)
    }
    # Classes/arms the file names that the school doesn't have yet, keyed by
    # lowercase name; the first spelling in the file is the one created.
    new_classes = {}
    new_arms = {}
    seen = {}
    for _line, values in raw_rows:
        key = values['admission_number'].lower()
        if key:
            seen[key] = seen.get(key, 0) + 1

    rows = []
    for line, values in raw_rows:
        errors = []
        warnings = []
        clean = {}
        for field in ('first_name', 'last_name', 'admission_number'):
            value = values[field]
            if not value:
                errors.append(f'{field.replace("_", " ").capitalize()} is required.')
            elif len(value) > (50 if field == 'admission_number' else 150):
                errors.append(f'{field.replace("_", " ").capitalize()} is too long.')
            clean[field] = value

        adm = values['admission_number'].lower()
        if adm and adm in existing:
            errors.append('A student with this admission number already exists.')
        elif adm and seen.get(adm, 0) > 1:
            errors.append('This admission number appears more than once in the file.')

        gender = GENDERS.get(values['gender'].lower())
        if gender is None:
            errors.append('Gender must be male, female or other (M/F also work).')
        clean['gender'] = gender

        for field, required in (('date_of_birth', True), ('admission_date', False)):
            raw = values.get(field, '')
            try:
                parsed = _parse_date(raw)
            except ValueError:
                errors.append(f'{field.replace("_", " ").capitalize()} "{raw}" is not a date (use YYYY-MM-DD or DD/MM/YYYY).')
                parsed = None
            if parsed is None and required and not raw:
                errors.append('Date of birth is required.')
            if parsed and parsed > today:
                errors.append(f'{field.replace("_", " ").capitalize()} is in the future.')
            clean[field] = parsed
        clean['admission_date'] = clean['admission_date'] or today

        raw_relationship = values.get('relationship', '')
        relationship = RELATIONSHIPS.get(raw_relationship.lower())
        if relationship is None:
            warnings.append(f'Relationship "{raw_relationship}" saved as guardian.')
        clean['guardian_name'] = values.get('guardian_name', '')[:255]
        clean['guardian_phone'] = values.get('guardian_phone', '')[:30]
        guardian_email = values.get('guardian_email', '').strip().lower()
        if guardian_email:
            try:
                validate_email(guardian_email)
            except ValidationError:
                errors.append(f'Parent email "{guardian_email}" is not a valid email address.')
        clean['guardian_email'] = guardian_email[:254]
        clean['relationship'] = relationship or Guardian.Relationship.GUARDIAN

        class_name = values.get('class', '')
        arm_name = values.get('arm', '')
        # class_key/arm_key name the target (existing or to-be-created);
        # they are resolved to real rows at apply time.
        clean['class_key'] = clean['arm_key'] = None
        display_class, display_arm = class_name or None, arm_name or None
        if class_name or arm_name:
            if term is None:
                warnings.append('Class ignored: choose a term to enrol into.')
            elif not class_name:
                errors.append('Arm given without a class.')
            else:
                class_key, arm_key = class_name.lower(), arm_name.lower()
                level = classes.get(class_key)
                if level is not None:
                    display_class = level.name
                    arm = arms.get((level.pk, arm_key)) if arm_name else None
                    if arm is None and not arm_name:
                        level_arms = [a for (lid, _n), a in arms.items() if lid == level.pk]
                        if len(level_arms) == 1:
                            arm = level_arms[0]
                    if arm is not None:
                        clean['class_key'], clean['arm_key'] = class_key, arm.name.lower()
                        display_arm = arm.name
                    elif not arm_name:
                        errors.append(
                            f'{level.name} has several arms; fill the arm column.' if level_arms
                            else f'{level.name} has no arms yet; fill the arm column.'
                        )
                    elif len(arm_name) > NAME_MAX:
                        errors.append('Arm name is too long.')
                    elif create_missing:
                        new_arms.setdefault((class_key, arm_key), (level.name, arm_name))
                        warnings.append(f'Arm "{arm_name}" will be created in {level.name}.')
                        clean['class_key'], clean['arm_key'] = class_key, arm_key
                    else:
                        errors.append(f'Unknown arm "{arm_name}" for {level.name}.')
                        new_arms.setdefault((class_key, arm_key), (level.name, arm_name))
                elif len(class_name) > NAME_MAX:
                    errors.append('Class name is too long.')
                elif not arm_name:
                    errors.append(f'Unknown class "{class_name}"; fill the arm column too so it can be created.')
                elif len(arm_name) > NAME_MAX:
                    errors.append('Arm name is too long.')
                else:
                    shown = new_classes.setdefault(class_key, class_name)
                    new_arms.setdefault((class_key, arm_key), (shown, arm_name))
                    display_class = shown
                    if create_missing:
                        warnings.append(f'Class "{shown}" and arm "{arm_name}" will be created.')
                        clean['class_key'], clean['arm_key'] = class_key, arm_key
                    else:
                        errors.append(f'Unknown class "{class_name}".')
        elif term is not None:
            warnings.append('No class given: the student is added but not enrolled.')

        rows.append(
            {
                'row': line,
                'first_name': clean['first_name'],
                'last_name': clean['last_name'],
                'admission_number': clean['admission_number'],
                'class_name': display_class,
                'arm_name': display_arm,
                'status': 'error' if errors else 'ok',
                'errors': errors,
                'warnings': warnings,
                '_clean': clean,
            }
        )

    valid = [r for r in rows if r['status'] == 'ok']
    result = {
        'columns': sorted(column_map),
        'term': {'id': str(term.pk), 'name': term.name, 'session': term.session.name} if term else None,
        'totals': {
            'rows': len(rows),
            'valid': len(valid),
            'errors': len(rows) - len(valid),
            'will_enroll': sum(1 for r in valid if r['_clean']['arm_key'] is not None),
        },
        # What the file needs that the school hasn't set up. With
        # create_missing these are created; without, those rows are errors.
        'missing': {
            'classes': sorted(new_classes.values(), key=str.lower),
            'arms': [
                {'class_name': c, 'arm_name': a}
                for c, a in sorted(new_arms.values(), key=lambda p: (p[0].lower(), p[1].lower()))
            ],
        },
        'create_missing': bool(create_missing),
        'created_classes': [],
        'created_arms': [],
        'rows': [{k: v for k, v in r.items() if k != '_clean'} for r in rows],
        'created': [],
        'applied': False,
    }
    if dry_run:
        return result
    if result['totals']['errors'] and not skip_invalid:
        raise ValidationError(
            {'detail': 'Fix the rows with errors, or choose to import only the valid rows.'}
        )
    if not valid:
        raise ValidationError({'detail': 'There are no valid rows to import.'})

    created = []
    with transaction.atomic():
        # Create only what the rows being imported actually use.
        used = {(r['_clean']['class_key'], r['_clean']['arm_key']) for r in valid if r['_clean']['arm_key']}
        for class_key, arm_key in sorted(used):
            level = classes.get(class_key)
            if level is None:
                level = ClassLevel.objects.create(name=new_classes[class_key])
                classes[class_key] = level
                result['created_classes'].append(level.name)
            if (level.pk, arm_key) not in arms:
                arm = Arm.objects.create(class_level=level, name=new_arms[(class_key, arm_key)][1])
                arms[(level.pk, arm_key)] = arm
                result['created_arms'].append({'class_name': level.name, 'arm_name': arm.name})
        for row in valid:
            clean = row['_clean']
            level = classes.get(clean['class_key']) if clean['arm_key'] else None
            arm = arms[(level.pk, clean['arm_key'])] if level else None
            student = Student.objects.create_with_linking_code(
                first_name=clean['first_name'],
                last_name=clean['last_name'],
                date_of_birth=clean['date_of_birth'],
                gender=clean['gender'],
                admission_number=clean['admission_number'],
                admission_date=clean['admission_date'],
            )
            if clean['guardian_name'] or clean['guardian_phone'] or clean['guardian_email']:
                guardian = Guardian.objects.create(
                    full_name=clean['guardian_name'],
                    phone_number=clean['guardian_phone'],
                    email=clean['guardian_email'],
                    relationship_to_student=clean['relationship'],
                )
                StudentGuardianLink.objects.create(
                    student=student, guardian=guardian, is_primary_contact=True,
                )
            if term is not None and arm is not None:
                Enrollment.objects.create(
                    student=student,
                    class_level=level,
                    arm=arm,
                    session=term.session,
                    term=term,
                )
            code = student.linking_codes.filter(is_used=False).values_list('code', flat=True).first()
            created.append(
                {
                    'id': str(student.pk),
                    'name': f'{student.last_name}, {student.first_name}',
                    'admission_number': student.admission_number,
                    'class_name': level.name if arm else None,
                    'arm_name': arm.name if arm else None,
                    'linking_code': code,
                    'guardian_phone': clean['guardian_phone'],
                    'guardian_email': clean['guardian_email'],
                }
            )
    result['created'] = created
    result['applied'] = True
    return result


def template_csv() -> str:
    """A ready-to-fill CSV with the expected headers and one example row."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(TEMPLATE_HEADER)
    writer.writerow(
        ['Adaeze', 'Okafor', 'ADM-2026-001', '14/03/2014', 'female',
         date.today().isoformat(), 'Ngozi Okafor', '08031234567', 'ngozi.okafor@example.com',
         'mother', 'JSS1', 'A']
    )
    return out.getvalue()

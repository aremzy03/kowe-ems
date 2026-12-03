"""
CSV exports shared by every list: streaming, Excel-friendly, logged.

Each export view builds a header row and an iterable of rows, then calls
``csv_export``. The file:

- starts with a UTF-8 byte-order mark so Excel opens ₦ and accented names
  correctly;
- is streamed row by row, so a big school does not build it in memory;
- guards against spreadsheet formula injection: a text cell that starts
  with ``= + - @`` (or a tab / carriage return) gets a leading apostrophe,
  so a student named ``=HYPERLINK(...)`` shows as text, not a formula.
  Numbers are written as-is.

Every download is recorded in ``DataExportLog``; finance exports are also
written to the finance log.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from decimal import Decimal

from django.http import StreamingHttpResponse
from django.utils import timezone

from academics.models import DataExportLog

BOM = '﻿'
_FORMULA_START = ('=', '+', '-', '@', '\t', '\r')


class _Echo:
    """File-like object whose ``write`` returns the line instead of storing it."""

    def write(self, value):
        return value


def cell(value):
    """One CSV cell: blanks for None, plain numbers, dates as ISO, safe text."""
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if isinstance(value, (int, float, Decimal)):
        return str(value)
    if isinstance(value, datetime):
        return timezone.localtime(value).strftime('%Y-%m-%d %H:%M')
    if isinstance(value, date):
        return value.isoformat()
    text = str(value)
    if text.startswith(_FORMULA_START):
        return "'" + text
    return text


def export_filename(*parts):
    """``students-jss1-a-2026-12-02.csv`` from readable parts."""
    words = [str(p) for p in parts if p]
    slug = re.sub(r'[^a-z0-9]+', '-', '-'.join(words).lower()).strip('-')
    return f'{slug or "export"}-{timezone.localdate().isoformat()}.csv'


def csv_export(*, request, kind, filename, header, rows, filters=None, finance_log=False):
    """
    Log the download and stream ``header`` + ``rows`` as a CSV attachment.

    ``rows`` must be a list (so the row count is known for the log); each
    row is a sequence of raw values passed through ``cell``.
    """
    filters = {k: v for k, v in (filters or {}).items() if v not in (None, '')}
    DataExportLog.objects.create(
        kind=kind, actor=request.user, filters=filters, row_count=len(rows),
    )
    if finance_log:
        from finance.models import FinanceAuditLog

        FinanceAuditLog.objects.create(
            action=FinanceAuditLog.Action.DATA_EXPORTED,
            actor=request.user,
            details={'kind': kind, 'rows': len(rows), 'filters': filters},
        )

    writer = csv.writer(_Echo())

    def stream():
        yield BOM
        yield writer.writerow(header)
        for row in rows:
            yield writer.writerow([cell(v) for v in row])

    response = StreamingHttpResponse(stream(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Cache-Control'] = 'no-store'
    return response

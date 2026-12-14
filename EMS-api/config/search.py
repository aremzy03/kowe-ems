"""Free-text search over name-like columns."""

from django.db.models import Q

MAX_WORDS = 8


def search_q(text, *fields):
    """
    Match rows where every word of ``text`` appears in at least one field, so
    "Ada Okafor", "Okafor, Ada" and "ada oka" all find Ada Okafor.
    """
    q = Q()
    for word in text.replace(',', ' ').split()[:MAX_WORDS]:
        any_field = Q()
        for field in fields:
            any_field |= Q(**{f'{field}__icontains': word})
        q &= any_field
    return q


def student_search_q(text, prefix=''):
    """Student name or admission number; ``prefix='student__'`` from a related row."""
    return search_q(
        text, f'{prefix}first_name', f'{prefix}last_name', f'{prefix}admission_number',
    )

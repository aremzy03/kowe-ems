"""
Find schools by name for kowe.app/login (EMS-School-Name-Search-Playbook.md, D2).

Every query word must appear in the school's normalised name. No fuzzy
matching: "brite" does not find "Bright". At most three results, and never a
count of the rest.
"""
import re
import unicodedata

from django.db.models import Case, IntegerField, Value, When
from django_tenants.utils import get_public_schema_name

MAX_RESULTS = 3
MIN_LETTERS = 3
MAX_QUERY = 80

_DROP = re.compile(r"['’‘.]")
_SPACE = re.compile(r'[^a-z0-9]+')


def normalise_for_search(text) -> str:
    """Lowercase, no accents or punctuation, single spaces: "St. Mary's" -> "st marys"."""
    text = unicodedata.normalize('NFKD', str(text or '').lower())
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    text = _DROP.sub('', text).replace('&', ' and ')
    return _SPACE.sub(' ', text).strip()


def query_words(query) -> list[str]:
    """The words a query searches for; [] when it is too short to search."""
    words = normalise_for_search(str(query or '')[:MAX_QUERY]).split()
    if len(words) > 1:
        words = [w for w in words if len(w) > 1]
    if sum(len(w) for w in words) < MIN_LETTERS:
        return []
    return words


def search_schools(query):
    """Up to three active schools listed by name whose name holds every query word."""
    from platform_admin.models import Tenant

    words = query_words(query)
    if not words:
        return []
    schools = Tenant.objects.filter(is_active=True, listed_by_name=True).exclude(
        schema_name=get_public_schema_name(),
    )
    for word in words:
        schools = schools.filter(search_name__contains=word)
    first = words[0]
    schools = schools.annotate(
        _starts=Case(
            When(search_name__startswith=first, then=Value(0)),
            default=Value(1),
            output_field=IntegerField(),
        ),
    ).order_by('_starts', 'school_name')
    return list(schools[:MAX_RESULTS])

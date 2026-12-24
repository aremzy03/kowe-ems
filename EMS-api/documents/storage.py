"""
The one entry point for reading and writing stored files.

Every object key starts with the current tenant schema and is built only by
``tenant_key()``. No other code builds keys by hand, and every read, write
and delete here refuses a key that belongs to another schema, so one school
can never touch another school's files even if a key leaks into the wrong
code path.

Backends: ``FileSystemStorage`` under ``MEDIA_ROOT`` (local dev, tests) or
Cloudflare R2 through django-storages (production, ``STORAGE_BACKEND=r2``).

Key layout::

    {schema}/report-cards/{term_id}/{student_id}/v{n}-{sha256[:16]}-{token}.pdf
    {schema}/receipts/{payment_id}/v{n}-{token}.pdf
    {schema}/transcripts/{issued_id}/v{n}-{token}.pdf
    {schema}/branding/logo-{uuid}.{ext}
    {schema}/branding/signature-{uuid}.{ext}
"""

import re

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import connection
from django_tenants.utils import get_public_schema_name


class StorageKeyError(RuntimeError):
    """A key was built or used outside the current tenant's namespace."""


def _current_schema() -> str:
    schema = getattr(connection, 'schema_name', None)
    if not schema or schema == get_public_schema_name():
        raise StorageKeyError('Stored files belong to a school; no tenant schema is active.')
    return schema


def tenant_key(*parts) -> str:
    """``"{schema}/" + "/".join(parts)`` for the active tenant schema.

    Parts may be strings, UUIDs or ints. Raises ``StorageKeyError`` on the
    public schema, with no parts, or when a part is empty, starts with
    ``/`` or contains ``..``, a backslash or an empty path segment.
    """
    schema = _current_schema()
    if not parts:
        raise StorageKeyError('A storage key needs at least one part.')
    clean = []
    for part in parts:
        text = str(part)
        if (
            not text
            or text.startswith('/')
            or '\\' in text
            or '..' in text
            or any(segment in ('', '.') for segment in text.split('/'))
        ):
            raise StorageKeyError(f'Unsafe storage key part: {text!r}')
        clean.append(text)
    return f'{schema}/' + '/'.join(clean)


def _own(key: str) -> str:
    """Return ``key`` if it belongs to the active tenant, else raise."""
    schema = _current_schema()
    if not key.startswith(f'{schema}/') or '..' in key:
        raise StorageKeyError('Storage key does not belong to the active school.')
    return key


def save_bytes(key: str, data: bytes, content_type: str) -> str:
    """Write ``data`` at ``key`` and return the saved key.

    Keys are unique by construction (hash, uuid or version). If one already
    exists the backend picks a free name instead of overwriting; the
    returned key is the one actually written.
    """
    content = ContentFile(data)
    content.content_type = content_type  # S3Storage sends it as ContentType
    return default_storage.save(_own(key), content)


def read_bytes(key: str) -> bytes:
    with default_storage.open(_own(key), 'rb') as handle:
        return handle.read()


def delete(key: str) -> None:
    """Delete ``key``. A missing object is not an error."""
    default_storage.delete(_own(key))


def exists(key: str) -> bool:
    return default_storage.exists(_own(key))


def delete_school_files(schema_name: str) -> int:
    """
    Delete every file of a school that no longer exists.

    The one function that works outside a school's own schema, so it refuses
    a school that is still there. Returns how many files were deleted.
    """
    from django_tenants.utils import get_tenant_model

    if not re.fullmatch(r'[a-z][a-z0-9_]*', schema_name) or schema_name == get_public_schema_name():
        raise StorageKeyError(f'Not a school: {schema_name!r}')
    if get_tenant_model().objects.filter(schema_name=schema_name).exists():
        raise StorageKeyError(f'{schema_name} still exists; its files are kept.')
    return _delete_folder(schema_name)


def _delete_folder(path: str) -> int:
    try:
        folders, files = default_storage.listdir(path)
    except FileNotFoundError:
        return 0
    count = 0
    for name in files:
        if name:
            default_storage.delete(f'{path}/{name}')
            count += 1
    for name in folders:
        if name:
            count += _delete_folder(f'{path}/{name}')
    try:
        default_storage.path(path)
    except NotImplementedError:
        return count  # R2 has no folders
    default_storage.delete(path)
    return count

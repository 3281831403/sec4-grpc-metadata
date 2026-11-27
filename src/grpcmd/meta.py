"""Metadata handling for a small gRPC style service.

The service receives metadata as an ordered list of key and value pairs.  Keys
are ASCII strings, values are either text or raw bytes.  Before a request is
authorized the pairs are parsed into a mapping, checked against the service
policy and reduced to the metadata that is visible to the application.
"""

from __future__ import annotations

DEFAULT_MAX_VALUE_BYTES = 1024
DEFAULT_RESERVED_PREFIXES = ("grpc-",)
DEFAULT_AUTH_KEY = "authorization"
DEFAULT_AUTH_SCHEME = "Bearer"

_ALLOWED_KEY_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyz0123456789._-"
)


def normalize_key(key):
    """Return the canonical form of a metadata key.

    Keys are lower-cased and restricted to lower-case letters, digits, dots,
    underscores and hyphens.  Raises TypeError for non-string keys and
    ValueError for keys that cannot appear on the wire.
    """
    if not isinstance(key, str):
        raise TypeError("metadata key must be a string")
    if not key:
        raise ValueError("metadata key must not be empty")
    normalized = key.lower()
    if any(character not in _ALLOWED_KEY_CHARS for character in normalized):
        raise ValueError("metadata key contains illegal characters: " + repr(key))
    return normalized


def parse_metadata(pairs):
    """Parse key and value pairs into a mapping of key to value list.

    Repeated keys are merged in submission order; an illegal key aborts
    parsing instead of being silently dropped.
    """
    metadata = {}
    for key, value in pairs:
        normalized = normalize_key(key)
        if not isinstance(value, (str, bytes)):
            raise TypeError("metadata value must be str or bytes")
        metadata[normalized] = merge_values(metadata.get(normalized, []), [value])
    return metadata


def merge_values(existing, incoming):
    """Combine the values of a repeated metadata key, preserving order."""
    return list(existing or []) + list(incoming or [])


def check_reserved(key, policy):
    """Return True when the key may be exposed to the application."""
    policy = policy or {}
    prefixes = policy.get("reserved_prefixes", DEFAULT_RESERVED_PREFIXES)
    return not any(key.startswith(prefix) for prefix in prefixes)


def check_length(value, policy):
    """Return True when the value fits within the policy size limit.

    Length is measured in bytes: strings are encoded as UTF-8 first while
    byte strings are measured directly.
    """
    policy = policy or {}
    limit = policy.get("max_value_bytes", DEFAULT_MAX_VALUE_BYTES)
    if isinstance(value, bytes):
        size = len(value)
    elif isinstance(value, str):
        size = len(value.encode("utf-8"))
    else:
        raise TypeError("metadata value must be str or bytes")
    return size <= limit


def authorize(meta, policy):
    """Return True when the request carries acceptable credentials.

    Every value attached to the authorization key after merging must pass,
    so a repeated key can never smuggle an empty or mismatched credential
    past the check.
    """
    policy = policy or {}
    try:
        auth_key = normalize_key(policy.get("auth_key", DEFAULT_AUTH_KEY))
    except (TypeError, ValueError):
        return False
    scheme = policy.get("auth_scheme", DEFAULT_AUTH_SCHEME)
    expected = policy.get("auth_token")

    values = (meta or {}).get(auth_key)
    if isinstance(values, (str, bytes)):
        values = [values]
    if not values:
        return False

    prefix = scheme + " "
    for value in values:
        if not isinstance(value, str):
            return False
        if not value.startswith(prefix):
            return False
        token = value[len(prefix) :]
        if not token:
            return False
        if expected is not None and token != expected:
            return False
    return True


def _as_value_list(values):
    if isinstance(values, (str, bytes)):
        return [values]
    if isinstance(values, (list, tuple)):
        return list(values)
    return [values]


def _check_metadata(meta, policy):
    """Return the list of problems found in already parsed metadata."""
    policy = policy or {}
    problems = []
    for key, values in (meta or {}).items():
        try:
            normalized = normalize_key(key)
        except (TypeError, ValueError):
            problems.append("invalid metadata key: " + repr(key))
            continue
        if not check_reserved(normalized, policy):
            problems.append("reserved metadata key: " + normalized)
        for value in _as_value_list(values):
            if not isinstance(value, (str, bytes)):
                problems.append("invalid metadata value for key " + normalized)
            elif not check_length(value, policy):
                problems.append("metadata value for key " + normalized + " is too long")
    return problems


def validate_metadata(meta, policy=None):
    """Return the list of problems found in a metadata mapping.

    Covers illegal keys, reserved prefixes and over-length values using the
    supplied policy or the service defaults.
    """
    return _check_metadata(meta, policy or {})


def metadata_batch(requests, policy):
    """Validate a batch of requests and return problems per request id.

    Each request is checked against its own metadata; requests never share
    state with one another.
    """
    results = {}
    for index, request in enumerate(requests or []):
        request_id = request.get("id", str(index))
        results[request_id] = _check_metadata(
            request.get("metadata") or {}, policy
        )
    return results

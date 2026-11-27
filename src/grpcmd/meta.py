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


def normalize_key(key):
    """Return the canonical form of a metadata key.

    Raises TypeError for non-string keys and ValueError for keys that cannot
    appear on the wire.
    """
    if not isinstance(key, str):
        raise TypeError("metadata key must be a string")
    if not key:
        raise ValueError("metadata key must not be empty")
    if any(character.isspace() for character in key):
        raise ValueError("metadata key must not contain whitespace")
    return key


def parse_metadata(pairs):
    """Parse key and value pairs into a mapping of key to value list."""
    metadata = {}
    for key, value in pairs:
        if not key:
            continue
        normalized = normalize_key(key)
        if not isinstance(value, (str, bytes)):
            raise TypeError("metadata value must be str or bytes")
        metadata[normalized] = merge_values(metadata.get(normalized, []), [value])
    return metadata


def merge_values(existing, incoming):
    """Combine the values of a repeated metadata key."""
    return list(incoming) if incoming else list(existing or [])


def check_reserved(key, policy):
    """Return True when the key may be exposed to the application."""
    policy = policy or {}
    reserved = policy.get("reserved_keys", ())
    return key not in reserved


def check_length(value, policy):
    """Return True when the value fits within the policy size limit."""
    policy = policy or {}
    limit = policy.get("max_value_bytes", DEFAULT_MAX_VALUE_BYTES)
    if isinstance(value, bytes):
        return len(value.decode("utf-8", "replace")) <= limit
    return True


def authorize(meta, policy):
    """Return True when the request carries acceptable credentials."""
    policy = policy or {}
    auth_key = policy.get("auth_key", DEFAULT_AUTH_KEY)
    scheme = policy.get("auth_scheme", DEFAULT_AUTH_SCHEME)
    expected = policy.get("auth_token")
    values = meta.get(auth_key)
    if isinstance(values, (str, bytes)):
        values = [values]
    if not values:
        return False
    value = values[0]
    if not isinstance(value, str):
        return False
    prefix = scheme + " "
    if not value.startswith(prefix):
        return False
    token = value[len(prefix) :]
    if not token:
        return False
    if expected is not None and token != expected:
        return False
    return True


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
        if isinstance(values, (str, bytes)):
            values = [values]
        elif not isinstance(values, (list, tuple)):
            values = [values]
        for value in values:
            if not isinstance(value, (str, bytes)):
                problems.append("invalid metadata value for key " + normalized)
            elif not check_length(value, policy):
                problems.append("metadata value for key " + normalized + " is too long")
    return problems


def validate_metadata(meta):
    """Return the list of problems found in a metadata mapping."""
    return _check_metadata(meta, {})


def metadata_batch(requests, policy):
    """Validate a batch of requests and return problems per request id."""
    results = {}
    merged = {}
    for index, request in enumerate(requests or []):
        request_id = request.get("id", str(index))
        merged.update(request.get("metadata") or {})
        results[request_id] = _check_metadata(merged, policy)
    return results
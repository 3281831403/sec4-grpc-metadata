import pytest

from grpcmd import (
    check_reserved,
    merge_values,
    metadata_batch,
    normalize_key,
    parse_metadata,
)


def test_parse_metadata_merges_repeated_keys():
    meta = parse_metadata(
        [("X-User", "alice"), ("x-user", "bob"), ("X-Trace", "t-1")]
    )
    assert meta["x-user"] == ["alice", "bob"]
    assert meta["x-trace"] == ["t-1"]


def test_normalize_key_lowercases_and_validates_charset():
    assert normalize_key("X-Request-ID") == "x-request-id"
    with pytest.raises(ValueError):
        normalize_key("x request")


def test_merge_values_keeps_order():
    assert merge_values(["a", "b"], ["c"]) == ["a", "b", "c"]
    assert merge_values([], ["only"]) == ["only"]


def test_check_reserved_rejects_grpc_prefix():
    policy = {"reserved_prefixes": ["grpc-"]}
    assert check_reserved("grpc-timeout", policy) is False
    assert check_reserved("x-user", policy) is True


def test_metadata_batch_keeps_requests_independent():
    requests = [
        {"id": "first", "metadata": {"x-first": [123]}},
        {"id": "second", "metadata": {"x-user": ["alice"]}},
    ]
    result = metadata_batch(requests, {})
    assert result["first"]
    assert result["second"] == []
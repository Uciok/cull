import uuid

import cv2
import numpy as np
import pytest

from cull.storage import (
    PREVIEW_EDGE,
    THUMB_EDGE,
    MemoryStorage,
    photo_storage_keys,
    render_jpeg,
)


def _decode(data: bytes) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)


def test_render_jpeg_downscales_to_long_edge() -> None:
    img = np.zeros((2000, 3000, 3), np.uint8)
    assert _decode(render_jpeg(img, THUMB_EDGE)).shape[:2] == (267, 400)
    assert _decode(render_jpeg(img, PREVIEW_EDGE)).shape[:2] == (1067, 1600)


def test_render_jpeg_never_upscales() -> None:
    img = np.zeros((200, 300, 3), np.uint8)
    assert _decode(render_jpeg(img, PREVIEW_EDGE)).shape[:2] == (200, 300)


def test_memory_storage_round_trip_and_missing_key() -> None:
    s = MemoryStorage()
    s.put("a/b.jpg", b"x")
    assert s.get("a/b.jpg") == b"x"
    with pytest.raises(KeyError):
        s.get("nope")


def test_photo_storage_keys() -> None:
    job, photo = uuid.uuid4(), uuid.uuid4()
    assert photo_storage_keys(job, photo) == (
        f"jobs/{job}/{photo}/thumb.jpg",
        f"jobs/{job}/{photo}/preview.jpg",
    )


def test_ensure_bucket_tolerates_a_concurrent_create() -> None:
    """api and worker start together; the one that loses the create race must not crash."""
    from botocore.stub import Stubber

    from cull.storage import S3Storage

    s = S3Storage("http://s3.invalid:8333", "cull", "k", "s")
    with Stubber(s.client) as stub:
        stub.add_client_error("head_bucket", http_status_code=404, service_error_code="404")
        stub.add_client_error(
            "create_bucket", http_status_code=409, service_error_code="BucketAlreadyOwnedByYou"
        )
        s.ensure_bucket()
        stub.assert_no_pending_responses()


def test_ensure_bucket_still_raises_other_errors() -> None:
    from botocore.exceptions import ClientError
    from botocore.stub import Stubber

    from cull.storage import S3Storage

    s = S3Storage("http://s3.invalid:8333", "cull", "k", "s")
    with Stubber(s.client) as stub:
        stub.add_client_error("head_bucket", http_status_code=404, service_error_code="404")
        stub.add_client_error(
            "create_bucket", http_status_code=403, service_error_code="AccessDenied"
        )
        with pytest.raises(ClientError):
            s.ensure_bucket()

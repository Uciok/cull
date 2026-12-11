"""Derived images (thumbnails, previews) and where they are stored.

Only these derived JPEGs go to object storage; originals stay on the read-only mount.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

import boto3
import cv2
import numpy as np
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

THUMB_EDGE = 400
PREVIEW_EDGE = 1600


def render_jpeg(bgr: np.ndarray, long_edge: int, quality: int = 85) -> bytes:
    """Encode as JPEG, downscaled so the long edge is at most `long_edge` (never upscaled)."""
    h, w = bgr.shape[:2]
    scale = long_edge / max(h, w)
    if scale < 1:
        size = (round(w * scale), round(h * scale))
        bgr = cv2.resize(bgr, size, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", np.ascontiguousarray(bgr), [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("JPEG encoding failed")
    return bytes(buf)


def photo_storage_keys(job_id: UUID, photo_id: UUID) -> tuple[str, str]:
    base = f"jobs/{job_id}/{photo_id}"
    return f"{base}/thumb.jpg", f"{base}/preview.jpg"


class Storage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...

    def get(self, key: str) -> bytes:
        """Raises KeyError when the key does not exist."""
        ...


class MemoryStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, data: bytes) -> None:
        self.objects[key] = data

    def get(self, key: str) -> bytes:
        return self.objects[key]


_ALREADY_THERE = {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}


class S3Storage:
    """S3 API client; in compose it talks to SeaweedFS on the internal network."""

    def __init__(self, endpoint: str, bucket: str, access_key: str, secret_key: str) -> None:
        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="us-east-1",
            config=BotoConfig(s3={"addressing_style": "path"}),
        )

    def ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError:
            try:
                self.client.create_bucket(Bucket=self.bucket)
            except ClientError as e:
                # api and worker start together: losing the create race is fine.
                if e.response.get("Error", {}).get("Code") not in _ALREADY_THERE:
                    raise

    def put(self, key: str, data: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType="image/jpeg")

    def get(self, key: str) -> bytes:
        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in {"NoSuchKey", "404"}:
                raise KeyError(key) from e
            raise
        data: bytes = obj["Body"].read()
        return data

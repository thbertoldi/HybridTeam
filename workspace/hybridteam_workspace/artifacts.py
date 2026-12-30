"""Bounded private PNG objects. SQLite owns the receipt and all authorization decisions."""

import hashlib
import os
import re
from contextlib import closing
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from fastapi import HTTPException

MAX_PNG = 1024 * 1024
PREFIX = "hybridteam/v1/"


def required(name: str) -> str:
    value = os.getenv("HT_ARTIFACT_S3_" + name, "")
    if not value or value.strip() != value:
        raise ValueError(f"Set HT_ARTIFACT_S3_{name} for S3 capture storage.")
    return value


def s3_client(endpoint: str, region: str):
    try:
        from boto3.session import Session
        from botocore.config import Config
    except ImportError:
        raise ValueError("Install the Studio s3 extra to use S3 capture storage.") from None
    return Session().client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=required("ACCESS_KEY_ID"),
        aws_secret_access_key=required("SECRET_ACCESS_KEY"),
        aws_session_token=os.getenv("HT_ARTIFACT_S3_SESSION_TOKEN") or None,
        verify=os.getenv("HT_ARTIFACT_S3_CA_BUNDLE") or True,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path", "payload_signing_enabled": True},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            connect_timeout=2,
            read_timeout=5,
            proxies={},
            retries={"mode": "standard", "total_max_attempts": 2},
        ),
    )


@dataclass(frozen=True)
class Objects:
    client: Any
    bucket: str
    project: str
    target: str

    def address(self, uid: str, side: str) -> dict[str, str]:
        if not re.fullmatch("[0-9a-f]{64}", uid) or side not in ("before", "after"):
            raise ValueError("Invalid capture key.")
        return {"Bucket": self.bucket, "Key": f"{PREFIX}{self.project}/{uid}/{side}.png"}

    def get(self, uid: str, side: str) -> bytes | None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            response = self.client.get_object(**self.address(uid, side))
            with closing(response["Body"]) as body:
                length = response.get("ContentLength")
                if not isinstance(length, int) or not 45 <= length <= MAX_PNG:
                    return None
                data = body.read(length + 1)
                return data if len(data) == length else None
        except ClientError as exc:
            if exc.response["Error"]["Code"] in ("NoSuchKey", "NotFound", "404"):
                return None
        except (BotoCoreError, OSError):
            pass
        raise HTTPException(503, "The capture store could not be read.") from None

    def put(self, uid: str, side: str, data: bytes) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            self.client.put_object(**self.address(uid, side), Body=data, ContentType="image/png")
        except (BotoCoreError, ClientError, OSError):
            raise HTTPException(503, "The capture could not be stored.") from None
        if self.get(uid, side) != data:
            raise HTTPException(503, "The stored capture could not be verified.")

    def delete_pair(self, uid: str) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            for side in ("before", "after"):
                self.client.delete_object(**self.address(uid, side))
        except (BotoCoreError, ClientError, OSError):
            raise HTTPException(503, "The expired captures could not be removed.") from None


@dataclass(frozen=True)
class Artifacts:
    retention_days: int | None = None
    objects: Objects | None = None

    @classmethod
    def configure(cls, scope: str) -> "Artifacts":
        mode = os.getenv("HT_ARTIFACT_STORE", "sqlite")
        days = os.getenv("HT_ARTIFACT_RETENTION_DAYS")
        if mode not in ("sqlite", "s3"):
            raise ValueError("HT_ARTIFACT_STORE must be sqlite or s3.")
        if (mode == "s3" or days is not None) and (
            not re.fullmatch(r"[1-9][0-9]{0,3}", days or "") or int(days) > 3650
        ):
            raise ValueError("Set HT_ARTIFACT_RETENTION_DAYS to an integer from 1 to 3650.")
        retention = int(days) if days else None
        if mode == "sqlite":
            if any(name.startswith("HT_ARTIFACT_S3_") for name in os.environ):
                raise ValueError("Set HT_ARTIFACT_STORE=s3 or remove the S3 capture settings.")
            return cls(retention)

        endpoint = required("ENDPOINT").removesuffix("/")
        url = urlsplit(endpoint)
        local = url.scheme == "http" and url.hostname in ("127.0.0.1", "::1")
        if (
            not (local or url.scheme == "https")
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or url.path
            or url.port == 0
            or re.search(r"[\s\\?#]", endpoint)
        ):
            raise ValueError("Use an HTTPS S3 origin or a loopback HTTP origin.")
        bucket = required("BUCKET")
        if not re.fullmatch("[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket) or ".." in bucket:
            raise ValueError("Set a valid S3 bucket name.")
        project = hashlib.sha256(scope.encode()).hexdigest()
        target = hashlib.sha256(f"{project}/{endpoint}/{bucket}".encode()).hexdigest()
        return cls(retention, Objects(s3_client(endpoint, required("REGION")), bucket, project, target))

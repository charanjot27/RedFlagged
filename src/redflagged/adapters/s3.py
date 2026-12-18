"""Blob store on S3. Buckets are encrypted and block public access (infra/template.yaml)."""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError

from redflagged.application.ports import TransientError


class S3BlobStore:
    def __init__(self, client: Any, bucket: str, kms_key_id: str | None = None) -> None:
        self.client = client
        self.bucket = bucket
        self.kms_key_id = kms_key_id or None

    def _sse(self) -> dict[str, str]:
        if self.kms_key_id:
            return {"ServerSideEncryption": "aws:kms", "SSEKMSKeyId": self.kms_key_id}
        return {"ServerSideEncryption": "AES256"}

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        try:
            self.client.put_object(
                Bucket=self.bucket, Key=key, Body=data, ContentType=content_type, **self._sse()
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {
                "SlowDown",
                "InternalError",
                "ServiceUnavailable",
            }:
                raise TransientError("s3 put") from exc
            raise

    def get(self, key: str) -> bytes:
        try:
            body: bytes = self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
            return body
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"NoSuchKey", "404"}:
                raise FileNotFoundError(key) from exc
            raise

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def presign_get(self, key: str, seconds: int = 600) -> str:
        url: str = self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=seconds
        )
        return url

    def presign_put(self, key: str, seconds: int = 900, content_type: str | None = None) -> str:
        """A one-time upload address for the throwaway computer, which has no AWS role at all."""
        params: dict[str, str] = {"Bucket": self.bucket, "Key": key, **self._sse()}
        if content_type:
            params["ContentType"] = content_type
        url: str = self.client.generate_presigned_url("put_object", Params=params, ExpiresIn=seconds)
        return url

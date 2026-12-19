"""Reads the tag Amazon GuardDuty Malware Protection for S3 puts on each scanned file.

GuardDuty scans every new object in the incoming bucket and tags it
``GuardDutyMalwareScanStatus`` = NO_THREATS_FOUND | THREATS_FOUND | UNSUPPORTED | ACCESS_DENIED | FAILED.
"""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError

from redflagged.adapters.aws_errors import call

TAG = "GuardDutyMalwareScanStatus"


class S3MalwareScanStatus:
    def __init__(self, s3: Any, bucket: str) -> None:
        self.s3 = s3
        self.bucket = bucket

    def status(self, blob_key: str) -> str | None:
        try:
            resp = call("s3", self.s3.get_object_tagging, Bucket=self.bucket, Key=blob_key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"NoSuchKey", "404"}:
                return None  # not there yet (or already deleted): keep waiting until the time limit
            raise
        for tag in resp.get("TagSet", []):
            if tag.get("Key") == TAG:
                return str(tag.get("Value"))
        return None

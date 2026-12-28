"""Opt-in defaults for Synapse's native media repository."""
import os
import re
from urllib.parse import urlsplit

from settings import secret


def media_defaults(config):
    for kind in ("local", "remote"):
        key = f"MATRIX_MEDIA_{kind.upper()}_DAYS"
        value = os.getenv(key)
        if value:
            if not re.fullmatch(r"[1-9][0-9]{0,4}", value):
                raise SystemExit(f"{key} must be a positive number of days or empty")
            config.setdefault("media_retention", {})[kind + "_media_lifetime"] = value + "d"
    bucket = os.getenv("MATRIX_S3_BUCKET")
    if not bucket:
        return
    if not re.fullmatch("[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket) or ".." in bucket:
        raise SystemExit("Invalid MATRIX_S3_BUCKET name")
    options = {"bucket": bucket, "region_name": os.getenv("MATRIX_S3_REGION") or "us-east-1",
               "access_key_id": secret("s3-access-key"), "secret_access_key": secret("s3-secret-key")}
    if endpoint := os.getenv("MATRIX_S3_ENDPOINT"):
        parsed = urlsplit(endpoint)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
            raise SystemExit("MATRIX_S3_ENDPOINT must be an HTTPS origin")
        options["endpoint_url"] = endpoint.rstrip("/")
    config["media_storage_providers"] = [{
        "module": "s3_storage_provider.S3StorageProviderBackend",
        "store_local": True, "store_remote": False, "store_synchronous": True, "config": options,
    }]

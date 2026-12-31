"""Verify independent bucket and database recovery with no original cache."""
from pathlib import Path
import json
import os
import sys
import urllib.request
from urllib.error import HTTPError

import boto3

endpoint = "http://127.0.0.1:8080/_matrix"
secrets = Path("/data/secrets")
s3 = boto3.client("s3", endpoint_url=os.environ["MATRIX_S3_ENDPOINT"], region_name="us-east-1",
                  aws_access_key_id="fixture", aws_secret_access_key="private")
bucket = os.environ["MATRIX_S3_BUCKET"]
body = dict(type="m.login.password", identifier=dict(type="m.id.user", user="tester"),
            password=(secrets / "initial-admin-password").read_text().strip())
request = urllib.request.Request(endpoint + "/client/v3/login", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
with urllib.request.urlopen(request, timeout=30) as response:
    token = json.load(response)["access_token"]
headers = {"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"}
payload = os.urandom(16384)
state = Path("/data/media-lab.json")


def upload():
    request = urllib.request.Request(endpoint + "/media/v3/upload", payload, headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)["content_uri"].rsplit("/", 1)[1]


def download(media_id):
    path = "/client/v1/media/download/localhost/" + media_id
    with urllib.request.urlopen(urllib.request.Request(endpoint + path, headers=headers), timeout=30) as response:
        return response.read()


def evict():
    for path in Path("/data/synapse/media/local_content").rglob("*"):
        if path.is_file() and path.read_bytes() == payload:
            path.unlink()
            return
    raise AssertionError("Local copy missing")


if len(sys.argv) > 1:
    media, hex_data = json.loads(state.read_text())
    payload = bytes.fromhex(hex_data)
    assert download(media) == payload
    print("Restored Synapse retrieved media from the second bucket")
else:
    # The bucket does not exist yet. A synchronous upload must fail.
    try:
        upload()
    except HTTPError as exc:
        assert 500 <= exc.code < 600
    else:
        raise AssertionError("Missing bucket did not fail upload")
    s3.create_bucket(Bucket=bucket)
    payload = os.urandom(16384)
    media = upload()
    assert download(media) == payload
    evict()
    assert download(media) == payload
    # Synapse can stream the provider response without populating the cache.
    for path in Path("/data/synapse/media/local_content").rglob("*"):
        if path.is_file() and path.read_bytes() == payload:
            path.unlink()
    s3.create_bucket(Bucket="lab-target")
    objects = s3.list_objects_v2(Bucket=bucket)["Contents"]
    assert objects
    for item in objects:
        s3.copy_object(CopySource={"Bucket": bucket, "Key": item["Key"]}, Key=item["Key"], Bucket="lab-target")
        s3.delete_object(Bucket=bucket, Key=item["Key"])
    state.write_text(json.dumps([media, payload.hex()]))
    print("Failed write, synchronous upload, cache miss and independent bucket copy passed")

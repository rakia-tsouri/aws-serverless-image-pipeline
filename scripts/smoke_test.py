#!/usr/bin/env python3
"""End-to-end smoke test against a deployed stack (standard library only).

    python scripts/smoke_test.py https://dxxxxxxxx.cloudfront.net          # happy path
    python scripts/smoke_test.py https://dxxxxxxxx.cloudfront.net --bad    # corrupt file -> FAILED
"""
import json
import struct
import sys
import time
import urllib.request
import uuid
import zlib


def make_png(width=640, height=420):
    """Tiny gradient PNG without third-party libraries."""
    rows = b"".join(
        b"\x00" + b"".join(bytes((x * 255 // width, y * 255 // height, 160)) for x in range(width))
        for y in range(height)
    )

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def request(url, data=None, headers=None, method=None):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=30) as res:
        raw = res.read()
        return res.status, (json.loads(raw) if raw else {})


def multipart(fields, filename, content):
    boundary = uuid.uuid4().hex
    parts = []
    for key, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n\r\n'.encode()
                 + content + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    site = sys.argv[1].rstrip("/")
    bad = "--bad" in sys.argv
    content = b"this is not an image" if bad else make_png()

    _, created = request(f"{site}/api/uploads", json.dumps({"filename": "smoke-test.png", "contentType": "image/png"}).encode(),
                         {"Content-Type": "application/json"}, "POST")
    image_id = created["imageId"]
    print(f"1. Pre-signed upload created for image {image_id}")

    body, content_type = multipart(created["upload"]["fields"], "smoke-test.png", content)
    status, _ = request(created["upload"]["url"], body, {"Content-Type": content_type}, "POST")
    print(f"2. Uploaded to S3 (HTTP {status})")

    for _ in range(60):
        time.sleep(2)
        _, item = request(f"{site}/api/images/{image_id}")
        print(f"   status = {item['status']}")
        if item["status"] == "DONE":
            print(f"3. Done. Thumbnail: {site}{item['thumbUrl']}\n          Web:       {site}{item['webUrl']}")
            sys.exit(1 if bad else 0)
        if item["status"] == "FAILED":
            print(f"3. Failed as expected: {item['error']}" if bad else f"3. FAILED: {item['error']}")
            sys.exit(0 if bad else 1)
    sys.exit("Timed out waiting for the workflow.")


if __name__ == "__main__":
    main()

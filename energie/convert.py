"""PDF or photo -> Markdown through docling-serve (local or hosted)."""
import json
import os
import urllib.error
import urllib.request
import uuid

from .documents import load

EXT = {'application/pdf': 'pdf', 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp', 'image/gif': 'gif'}


def convert_pdf(path, base_url, timeout=900, api_key=None, auth='x-api-key'):
    """Send one PDF or image to docling-serve /v1/convert/file and return its Markdown.

    auth: 'x-api-key' (docling-serve, IBM watsonx) or 'bearer' (Authorization: Bearer, e.g. RunDocling).
    """
    data, media = load(path)

    boundary = uuid.uuid4().hex
    body = b''.join([
        f'--{boundary}\r\nContent-Disposition: form-data; name="to_formats"\r\n\r\nmd\r\n'.encode(),
        # A fixed ASCII filename: real names carry diacritics and bullets.
        f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="document.{EXT[media]}"\r\n'
        f'Content-Type: {media}\r\n\r\n'.encode() + data + b'\r\n',
        f'--{boundary}--\r\n'.encode(),
    ])
    req = urllib.request.Request(
        base_url.rstrip('/') + '/v1/convert/file',
        data=body,
        headers={'Content-Type': f'multipart/form-data; boundary={boundary}', 'Accept': 'application/json'},
    )
    api_key = api_key or os.environ.get('DOCLING_API_KEY')
    if api_key:
        if auth == 'bearer':
            req.add_header('Authorization', f'Bearer {api_key}')
        else:
            req.add_header('X-Api-Key', api_key)

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            result = json.load(resp)
    except urllib.error.HTTPError as err:
        hint = ' (chybí nebo nesedí API klíč)' if err.code in (401, 403) else ''
        raise RuntimeError(f'docling {base_url}: HTTP {err.code}{hint}') from None
    if result.get('status') not in ('success', 'partial_success'):
        raise RuntimeError(f'docling-serve failed on {path}: {result.get("status")} {result.get("errors")}')
    return result['document']['md_content']

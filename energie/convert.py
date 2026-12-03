"""PDF -> Markdown through a local docling-serve instance."""
import json
import os
import urllib.request
import uuid


def convert_pdf(path, base_url, timeout=900):
    """Send one PDF to docling-serve /v1/convert/file and return its Markdown."""
    with open(path, 'rb') as f:
        data = f.read()

    boundary = uuid.uuid4().hex
    body = b''.join([
        f'--{boundary}\r\nContent-Disposition: form-data; name="to_formats"\r\n\r\nmd\r\n'.encode(),
        # A fixed ASCII filename: real names carry diacritics and bullets.
        f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="document.pdf"\r\n'
        f'Content-Type: application/pdf\r\n\r\n'.encode() + data + b'\r\n',
        f'--{boundary}--\r\n'.encode(),
    ])
    req = urllib.request.Request(
        base_url.rstrip('/') + '/v1/convert/file',
        data=body,
        headers={'Content-Type': f'multipart/form-data; boundary={boundary}', 'Accept': 'application/json'},
    )
    api_key = os.environ.get('DOCLING_API_KEY')
    if api_key:
        req.add_header('X-Api-Key', api_key)

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        result = json.load(resp)
    if result.get('status') not in ('success', 'partial_success'):
        raise RuntimeError(f'docling-serve failed on {path}: {result.get("status")} {result.get("errors")}')
    return result['document']['md_content']

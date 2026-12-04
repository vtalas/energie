"""Invoice files: PDFs and photos or scans (JPEG, PNG, HEIC from an iPhone, TIFF, WebP)."""
import subprocess
import tempfile
from pathlib import Path

SUFFIXES = {'.pdf', '.jpg', '.jpeg', '.png', '.heic', '.heif', '.webp', '.tif', '.tiff', '.gif'}
# Sent as they are; anything else (HEIC, TIFF) or a large photo is converted to JPEG first.
AS_IS = {'.pdf': 'application/pdf', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
         '.webp': 'image/webp', '.gif': 'image/gif'}
MAX_IMAGE_BYTES = 3_500_000  # the API takes 5 MB per image after base64, which adds a third
MAX_SIDE = 2400              # enough for small print on an A4 page


def is_document(path):
    return Path(path).suffix.lower() in SUFFIXES


def sniff(data):
    """File suffix for uploaded bytes, or None when they are neither a PDF nor a supported image."""
    if data.startswith(b'%PDF'):
        return '.pdf'
    if data.startswith(b'\xff\xd8\xff'):
        return '.jpg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return '.png'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return '.webp'
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return '.gif'
    if data[:4] in (b'II*\x00', b'MM\x00*'):
        return '.tif'
    if data[4:8] == b'ftyp' and data[8:12] in (b'heic', b'heix', b'heim', b'heis', b'mif1', b'msf1'):
        return '.heic'
    return None


def load(path):
    """(bytes, media type) ready to send: PDFs and small common images as they are, the rest as JPEG."""
    path = Path(path)
    media = AS_IS.get(path.suffix.lower())
    data = path.read_bytes()
    if media == 'application/pdf' or (media and len(data) <= MAX_IMAGE_BYTES):
        return data, media
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'page.jpg'
        # sips ships with macOS and reads HEIC, TIFF and the rest.
        subprocess.run(['sips', '-s', 'format', 'jpeg', '-s', 'formatOptions', '85', '-Z', str(MAX_SIDE), str(path),
                        '--out', str(out)], check=True, capture_output=True)
        return out.read_bytes(), 'image/jpeg'

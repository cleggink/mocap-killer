#!/usr/bin/env python3
"""Fetch PVA-Net (pvanet.pt) once Google Drive's public quota allows it again.

Designed to be run repeatedly by a systemd user timer: it is idempotent, it never leaves a
partial file behind, and it only registers the weight after the SHA-256 matches the pin in
`_rgbmocap/mocap/models.py`.

Exit codes
  0  imported, already imported, or still quota-blocked (retry later is the correct action)
  2  downloaded but failed verification (size/hash) -- worth a human look
  3  network/transport failure

The import itself runs inside the app's own runtime, so the receipt and the model gate are
exactly what the GUI would write.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / '_rgbmocap'
RUNTIME = APP / 'runtime' / 'bin' / 'python'
DOWNLOADS = ROOT / 'out' / 'downloads'
PART = DOWNLOADS / 'pvanet.pt.part'
DONE = DOWNLOADS / 'pvanet.imported.json'
LOG = ROOT / 'out' / 'pvanet_fetch.log'

MODEL_KEY = 'pva'
DRIVE_ID = '1dffyj3cdH1Myw2-tzgKTXryaO72Gbys1'
SHA256 = 'a6e5f95a287a45dc1e4944fe7381e7d0c5fe02d4009c5794b09717077a4e1a26'
MIN_BYTES = 3_000_000_000
UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/131.0 Safari/537.36')

UC = 'https://drive.google.com/uc?export=download&id=' + DRIVE_ID


def log(message: str) -> None:
    stamp = time.strftime('%Y-%m-%d %H:%M:%S')
    line = f'{stamp} {message}'
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open('a', encoding='utf-8') as handle:
        handle.write(line + '\n')


def get(url: str, *, stream_to: Path | None = None):
    request = urllib.request.Request(url, headers={'User-Agent': UA})
    return urllib.request.urlopen(request, timeout=120)


def html_text(payload: bytes) -> str:
    text = payload.decode('utf-8', 'replace')
    text = re.sub(r'<style.*?</style>', ' ', text, flags=re.S)
    text = re.sub(r'<[^>]+>', ' ', text)
    return ' '.join(text.split())


def is_quota(payload: bytes) -> bool:
    lowered = payload.lower()
    return b'quota exceeded' in lowered or b'too many users have viewed' in lowered


def confirm_url(payload: bytes) -> str | None:
    """Build the 'download anyway' URL that the Drive interstitial posts to."""
    text = payload.decode('utf-8', 'replace')
    uuid = re.search(r'name="uuid"\s+value="([^"]+)"', text)
    action = re.search(r'action="([^"]+)"', text)
    if not uuid:
        return None
    base = action.group(1) if action else 'https://drive.usercontent.google.com/download'
    query = urllib.parse.urlencode({'id': DRIVE_ID, 'export': 'download',
                                    'confirm': 't', 'uuid': uuid.group(1)})
    return f'{base}?{query}'


def download(url: str) -> tuple[str, str]:
    """Return (outcome, detail). outcome is 'file' | 'quota' | 'error'."""
    try:
        response = get(url)
    except urllib.error.HTTPError as error:
        return 'error', f'HTTP {error.code} for {url}'
    except urllib.error.URLError as error:
        return 'error', f'network: {error.reason}'

    kind = response.headers.get_content_type()
    length = int(response.headers.get('Content-Length') or 0)
    if kind == 'text/html':
        payload = response.read(200_000)
        if is_quota(payload):
            return 'quota', html_text(payload)[:200]
        follow = confirm_url(payload)
        if follow and follow != url:
            log('Drive returned the virus-scan interstitial; following the confirm link')
            response.close()
            return download(follow)
        return 'error', 'unexpected HTML: ' + html_text(payload)[:200]

    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    PART.unlink(missing_ok=True)
    digest = hashlib.sha256()
    written = 0
    started = time.monotonic()
    with PART.open('wb') as handle:
        while True:
            chunk = response.read(8 << 20)
            if not chunk:
                break
            handle.write(chunk)
            digest.update(chunk)
            written += len(chunk)
            if written % (256 << 20) < (8 << 20):
                log(f'downloaded {written / 1e9:.2f} GB of {length / 1e9:.2f} GB')
    response.close()
    elapsed = max(1e-6, time.monotonic() - started)
    log(f'download finished: {written} bytes in {elapsed:.0f}s '
        f'({written / elapsed / 1e6:.1f} MB/s), sha256 {digest.hexdigest()}')
    if length and written != length:
        return 'error', f'short read: {written} of {length} bytes'
    if written != PART.stat().st_size:
        return 'error', f'file size {PART.stat().st_size} != {written} written'
    actual = digest.hexdigest()
    if written < MIN_BYTES or actual != SHA256:
        PART.unlink(missing_ok=True)
        return 'verify', f'size {written} / sha256 {actual} does not match the pin'
    return 'file', f'{written} bytes, sha256 ok'


def import_model() -> int:
    script = (
        "import sys, json\n"
        f"sys.path.insert(0, {str(APP)!r})\n"
        "from mocap import models\n"
        f"path = models.import_model_file({MODEL_KEY!r}, {str(PART)!r})\n"
        "print(json.dumps({'imported': str(path), "
        "'ready': [m.relative for m in models.missing('pva')] == []}))\n"
    )
    result = subprocess.run([str(RUNTIME), '-I', '-X', 'utf8', '-c', script],
                            capture_output=True, text=True, timeout=1800)
    if result.returncode != 0:
        log(f'import failed rc={result.returncode}: {result.stderr.strip()[-400:]}')
        return 2
    payload = json.loads(result.stdout.strip().splitlines()[-1])
    if not payload.get('ready'):
        log(f'import ran but the model gate still reports it missing: {payload}')
        return 2
    PART.unlink(missing_ok=True)
    DONE.write_text(json.dumps({'imported': payload['imported'],
                                'sha256': SHA256,
                                'at': time.strftime('%Y-%m-%dT%H:%M:%S')}, indent=2),
                    encoding='utf-8')
    log(f'imported {payload["imported"]} and the model gate is satisfied')
    return 0


def main() -> int:
    if DONE.exists():
        log('already imported -- nothing to do')
        return 0
    free = shutil.disk_usage(DOWNLOADS if DOWNLOADS.exists() else ROOT).free
    if free < 4 * 1024 ** 3:
        log(f'not enough free space ({free / 1e9:.1f} GB); skipping this attempt')
        return 0

    log('attempting pvanet.pt')
    outcome, detail = download(UC)
    if outcome == 'quota':
        log(f'still quota-blocked (retry at the next timer tick): {detail}')
        return 0
    if outcome == 'error':
        log(f'attempt failed: {detail}')
        return 3
    if outcome == 'verify':
        log(f'verification failed: {detail}')
        return 2
    log('download verified; importing through the app runtime')
    return import_model()


if __name__ == '__main__':
    sys.exit(main())

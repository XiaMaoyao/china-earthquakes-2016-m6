"""Verify the actual anonymous Pages response after deployment."""
import hashlib
import os
from pathlib import Path
import time
import urllib.request

expected = hashlib.sha256(Path('index.html').read_bytes()).hexdigest()
base = os.environ['PAGE_URL'].rstrip('/') + '/'
for attempt in range(6):
    try:
        with urllib.request.urlopen(base + '?snapshot=' + expected[:16], timeout=30) as response:
            actual = hashlib.sha256(response.read()).hexdigest()
        if actual == expected:
            print('Anonymous published snapshot matches the validated source: ' + base)
            break
    except Exception as exc:
        print(type(exc).__name__ + ': ' + str(exc)[:200])
    if attempt == 5:
        raise SystemExit('Published snapshot does not match; inspect Pages deployment.')
    time.sleep(8)

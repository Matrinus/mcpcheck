"""Fixture server: truncated JSON response, then sleeps forever."""

import sys
import time

for line in sys.stdin:
    if '"initialize"' in line:
        break

sys.stdout.write('{"jsonrpc":"2.0","id":1,"result":')
sys.stdout.flush()
time.sleep(30)

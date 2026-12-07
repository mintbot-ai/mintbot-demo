"""Private, bounded RPC; no TCP listener, forwarded headers or filesystem API."""
import json
import os
import socketserver
from pathlib import Path

from . import pages

SOCKET = Path('/run/mintbot-demo-pages/renderer.sock')


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(4)
        line = self.rfile.readline(65537)
        if len(line) > 65536 or not line.endswith(b'\n'):
            return
        payload = json.loads(line)
        op = payload.pop('op')
        if op == 'ready':
            body = 'ready'
        elif op == 'join':
            body = pages.join(payload)
        elif op == 'statistics':
            body = pages.statistics(payload)
        else:
            return
        self.wfile.write(body.encode('utf-8'))


def serve(path=SOCKET):
    # RuntimeDirectory is private to the service and its root host bridge.
    path.unlink(missing_ok=True)
    os.umask(0o077)
    with socketserver.UnixStreamServer(str(path), Handler) as server:
        server.serve_forever()

"""The HTTP server class Rift Lord's loopback servers use: a ThreadingHTTPServer that
refuses a port another socket holds, on Windows as on Linux.

    httpd = loopback.Server(('127.0.0.1', port), Handler)    # OSError when the port is taken

http.server.HTTPServer sets SO_REUSEADDR. On Linux that only skips TIME_WAIT. On Windows it
lets a second socket bind a port another process is listening on, so a second Rift Lord
shared the first one's ports instead of moving to the next free one. On Windows this class
leaves SO_REUSEADDR off and binds with SO_EXCLUSIVEADDRUSE, which also stops another program
taking the port from it (Microsoft: "Using SO_REUSEADDR and SO_EXCLUSIVEADDRUSE").
"""

import os
import socket
from http.server import ThreadingHTTPServer

WINDOWS = os.name == 'nt'


class Server(ThreadingHTTPServer):
    allow_reuse_address = not WINDOWS

    def server_bind(self):
        if WINDOWS and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

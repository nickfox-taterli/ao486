#!/usr/bin/env python3
"""用一条 SSH 连接看 Z7-Lite 的 VGA 画面并操作键鼠."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import signal
import threading
import zlib

from ctl import Console, event, options
from frame import render


class View:
    def __init__(self, args):
        self.args = args
        self.link = None
        self.lock = threading.Lock()
        self.keys = set()
        self.buttons = 0
        self.image = b''
        self.serial = 0

    def connect(self):
        if self.link is None or self.link.proc.poll() is not None:
            if self.link is not None:
                self.link.close()
            self.link = Console(self.args.board, self.args.state, self.args.http)
        return self.link

    def frame(self):
        raw = self.connect().ask(b'changed')
        if raw:
            out = BytesIO()
            render(zlib.decompress(raw)).save(out, format="PNG", compress_level=1)
            self.image = out.getvalue()
            self.serial += 1
        return self.image, f'"vga-{self.serial}"'

    def input(self, events):
        c = self.connect()
        for action, *arg in events:
            if action in ('down', 'up'):
                name, = arg
                c.send(b'K'+event(name, action == 'up'))
                if action == 'down':
                    self.keys.add(name)
                else:
                    self.keys.discard(name)
            elif action == 'mouse':
                dx, dy, buttons = map(int, arg)
                c.mouse(dx, dy, buttons)
                self.buttons = buttons
            elif action == 'reset':
                if self.keys:
                    c.send(b'K'+b''.join(event(k, True) for k in self.keys))
                    self.keys.clear()
                if self.buttons:
                    c.mouse(0, 0, 0)
                    self.buttons = 0
            elif action == 'type':
                value, = arg
                if len(value) > 1024:
                    raise ValueError("单次粘贴限 1024 个字符")
                c.write(value.replace('\r\n','\n'))
            else:
                raise ValueError("输入命令无效")


class Handler(BaseHTTPRequestHandler):
    def handle_api(self):
        view = self.server.view
        mime = "application/json"
        tag = None
        code = 200
        try:
            if self.command == 'POST':
                if self.path != '/input' or self.headers.get_content_type() != mime:
                    return self.send_error(400)
                n = int(self.headers['Content-Length'])
                if not 0 < n <= 16384:
                    return self.send_error(413)
                events = json.loads(self.rfile.read(n))
                with view.lock:
                    view.input(events)
                data = b'{}'
            elif self.path == '/':
                mime = 'text/html; charset=utf-8'
                data = Path(__file__).with_suffix('.html').read_bytes()
                data = data.replace(b'const guestPort=0;', f'const guestPort={view.args.http or 0};'.encode())
            elif self.path == '/status':
                with view.lock:
                    data = view.connect().ask(b'status')
            elif self.path.partition('?')[0] == '/frame':
                mime = 'image/png'
                with view.lock:
                    data, tag = view.frame()
                if self.headers.get('If-None-Match') == tag:
                    data = b''
                    code = 304
            elif self.path == '/favicon.ico':
                code, data = 204, b''
            else:
                return self.send_error(404)
        except (KeyError, ValueError, TypeError, AttributeError):
            return self.send_error(400)
        except (OSError, EOFError, zlib.error) as err:
            return self.send_error(503, explain=str(err))
        self.send_response(code)
        self.send_header("Content-Type", mime)
        if code != 304:
            self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache" if tag else "no-store")
        if tag:
            self.send_header("ETag", tag)
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_GET = handle_api

    def log_message(self, fmt, *args):
        pass


if __name__ == '__main__':
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    p = argparse.ArgumentParser(description=__doc__)
    options(p)
    p.add_argument('--port', default=7010, type=int)
    p.add_argument('--http', nargs='?', type=int, const=8086, help='顺便转发客机网页, 默认 8086')
    a = p.parse_args()
    if a.http is not None and (not 0<a.http<65536 or a.http==a.port):
        p.error('客机端口需要在 1 到 65535 之间且和控制台端口不同')
    server = ThreadingHTTPServer(('127.0.0.1', a.port), Handler)
    server.view = View(a)
    print(f'http://127.0.0.1:{server.server_port}/', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        view = server.view
        with view.lock:
            if view.link:
                try:
                    if (view.keys or view.buttons) and view.link.proc.poll() is None:
                        view.input([('reset',)])
                except (OSError, EOFError):
                    pass
                finally:
                    view.link.close()

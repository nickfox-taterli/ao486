"""在本机浏览器看采集卡的实时画面, 通过同一条 JTAG 线操作键鼠."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import signal
from pathlib import Path
from contextlib import closing
from threading import Lock

from board import Board
from hdmi_stream import Video
from ide_host import Client, SOCKET
from inputs import key_events, mouse_packets, send


class Controls:
    def __init__(self, board):
        self.board = board
        self.lock = Lock()
        self.pressed = {}
        self.buttons = 0

    def event(self, action, *values):
        if action == "reset":
            for code in reversed(list(self.pressed)):
                self.event("up", code)
            if self.buttons:
                self.event("mouse", 0, 0, 0)
        elif action == "down":
            code, = values
            down, up = key_events([code])
            send(self.board, down)
            self.pressed[code] = up
        elif action == "up":
            code, = values
            if code in self.pressed:
                send(self.board, self.pressed[code])
                del self.pressed[code]
        elif action == "mouse":
            dx, dy, buttons = values
            if not (-2048 <= dx <= 2048 and -2048 <= dy <= 2048 and 0 <= buttons <= 7):
                raise ValueError("鼠标数据越界")
            if self.board.register(6) & 4:
                for packet in mouse_packets(dx, dy, buttons):
                    send(self.board, packet, True)
                self.buttons = buttons
            else:
                self.buttons = 0
        else:
            raise ValueError("未知输入")


class Viewer(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_request(self, *args):
        pass

    def end_headers(self):
        # 两个本地端口也算跨源. 只给本次联调页预览图片, 键鼠仍要求同源.
        preview = getattr(self.server, "preview", None)
        allowed = (self.command == "GET" and self.path.partition("?")[0] == "/preview" and
                   preview and self.headers.get("Origin") == preview)
        if allowed:
            self.send_header("Access-Control-Allow-Origin", preview)
            self.send_header("Vary", "Origin")
        self.send_header("Cross-Origin-Resource-Policy", "cross-origin" if allowed else "same-origin")
        super().end_headers()

    def reply(self, data, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(data)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self.reply(Path(__file__).with_suffix(".html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/live":
            self.video()
        elif self.path.partition("?")[0] == "/preview":
            try:
                image = self.server.video.read()
            except (TimeoutError, EOFError):
                return self.send_error(503)
            self.close_connection = True
            self.reply(image, "image/jpeg")
        elif self.path == "/status":
            with self.server.input.lock:
                board = self.server.input.board
                cpu = board.register(0)
                vga = board.register(8)
                data = [cpu >> 32, cpu >> 8 & 255, vga & 65535, vga >> 16 & 65535,
                        bool(board.register(6) & 4), bool(cpu & 2)]
            self.reply(json.dumps(data).encode(), "application/json")
        else:
            self.send_error(404)

    def video(self):
        video = self.server.video
        try:
            image = video.read()
        except (TimeoutError, EOFError):
            return self.send_error(503)
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=ffmpeg")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.connection.settimeout(3)
        try:
            while True:
                self.wfile.write(b"--ffmpeg\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(image))
                self.wfile.write(image)
                self.wfile.write(b"\r\n")
                image = video.read(image)
        except (OSError, EOFError):
            pass

    def do_POST(self):
        host = self.headers.get("Host", "")
        # 网页只向本机同源的接口发 JSON. 不把键鼠端口暴露在局域网里.
        if (self.path != "/input" or host.split(":")[0] not in ("127.0.0.1", "localhost")
                or self.headers.get("Origin") != "http://" + host
                or self.headers.get_content_type() != "application/json"):
            return self.send_error(403)
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 8192:
                raise ValueError("数据长度越界")
            events = json.loads(self.rfile.read(length))
            with self.server.input.lock:
                for event in events:
                    self.server.input.event(*event)
        except (TypeError, ValueError, KeyError):
            return self.send_error(400)
        except TimeoutError:
            return self.send_error(503)
        self.reply(b"ok", "text/plain")


if __name__ == "__main__":
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8042)
    parser.add_argument("--device", default="/dev/video0")
    parser.add_argument("--preview-port", type=int, help="允许这个本机联调端口读取预览图")
    parser.add_argument("--serial")
    parser.add_argument("--divisor", type=int, default=0)
    parser.add_argument("--client", action="store_true", help="通过正在供盘的进程操作")
    parser.add_argument("--socket", type=Path, default=SOCKET)
    args = parser.parse_args()
    link = Client(args.socket) if args.client else Board(args.serial, args.divisor)
    with link as board, closing(Video(args.device)) as video, \
            ThreadingHTTPServer(("127.0.0.1", args.port), Viewer) as server:
        if args.preview_port:
            server.preview = f"http://127.0.0.1:{args.preview_port}"
        server.video = video
        server.input = Controls(board)
        print(f"请打开 http://127.0.0.1:{server.server_port}/ , Ctrl+C 结束", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            with server.input.lock:
                server.input.event("reset")

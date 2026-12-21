"""一份采集同时给控制台和预览用. 慢的浏览器直接看最新一帧."""

import re
import select
import subprocess
from threading import Condition, Thread
import time


def packets(buf):
    # FFmpeg 的 mpjpeg 在每帧前写好长度. 管道读出的块可能只含半个头.
    while True:
        end = buf.find(b"\r\n\r\n")
        if end == -1:
            if len(buf) > 1024:
                raise IOError("采集帧头过长")
            return
        size = re.search(rb"\r\nContent-length: *([0-9]+)\r\n", buf[:end+2], re.I)
        if not size or int(size[1]) not in range(4, 4 << 20):
            raise IOError("采集帧长度不对")
        tail = end+4+int(size[1])
        if len(buf) < tail:
            return
        image = bytes(buf[end+4:tail])
        if image[:2] != b"\xff\xd8" or image[-2:] != b"\xff\xd9":
            raise IOError("JPEG 数据不完整")
        del buf[:tail]
        yield image


class Video:
    def __init__(self, device):
        self.cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "v4l2",
                    "-input_format", "yuyv422", "-video_size", "1280x720", "-framerate", "30",
                    "-i", device, "-threads", "1", "-q:v", "4", "-f", "mpjpeg", "-"]
        self.cv = Condition()
        self.until = 0
        self.stopping = False
        self.image = self.failure = None
        self.thread = Thread(target=self.run, daemon=True)
        self.thread.start()

    def read(self, previous=None):
        with self.cv:
            if self.stopping:
                raise EOFError
            if previous is None:
                previous = self.image
            self.until = time.monotonic()+(5 if self.image is None else 2)
            self.failure = None
            self.cv.notify_all()

            def ready():
                return self.stopping or self.failure or (self.image is not None and self.image is not previous)
            if not self.cv.wait_for(ready, timeout=5):
                raise TimeoutError("采集卡没有新画面")
            if self.stopping or self.failure:
                raise EOFError(self.failure)
            return self.image

    def receive(self, proc):
        data = bytearray()
        while True:
            with self.cv:
                if self.stopping or time.monotonic() > self.until:
                    self.image = None
                    return
            if not select.select([proc.stdout], [], [], .25)[0]:
                continue
            block = proc.stdout.read(65536)
            if not block:
                raise EOFError("采集进程退出了")
            data.extend(block)
            for image in packets(data):
                with self.cv:
                    self.image = image
                    self.cv.notify_all()

    def run(self):
        while True:
            with self.cv:
                self.cv.wait_for(lambda: self.stopping or self.until > time.monotonic())
                if self.stopping:
                    return
            try:
                with subprocess.Popen(self.cmd, stdout=subprocess.PIPE, bufsize=0) as proc:
                    try:
                        self.receive(proc)
                    finally:
                        # 即使浏览器关掉时管道已满, 也要放开采集卡.
                        proc.kill()
            except (OSError, EOFError) as error:
                with self.cv:
                    self.image = None
                    self.until = 0
                    self.failure = str(error)
                    self.cv.notify_all()

    def close(self):
        with self.cv:
            self.stopping = True
            self.cv.notify_all()
        self.thread.join()

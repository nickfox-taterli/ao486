"""从 UVC 采集卡取一帧, 可选自动核对八色彩条."""

import argparse
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageStat


def capture(device, path, skip):
    command = [
        "ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "v4l2",
        "-input_format", "yuyv422", "-video_size", "1280x720", "-framerate", "30",
        "-i", device, "-vf", f"select=gte(n\\,{skip})", "-frames:v", "1", str(path)
    ]
    # 手动截图恰好撞上验收时, 等另一帧采完. 无信号或别的错误照常报出来.
    for attempt in range(6):
        result = subprocess.run(command, stderr=subprocess.PIPE, timeout=15)
        if not result.returncode:
            break
        if attempt == 5 or b'Device or resource busy' not in result.stderr:
            raise IOError(result.stderr.decode(errors="replace").strip() or "采集卡取帧失败")
        time.sleep(.3)
    with Image.open(path) as image:
        return image.convert("RGB")


def check_picture(frame):
    # 采集卡在没有信号时也会交付一张黑图. 只看真正显示 PC 的中间区域.
    if max(ImageStat.Stat(frame.crop((160, 0, 1120, 720))).stddev) < 4:
        raise ValueError("画面接近纯色, 请检查信号和启动状态")


def capture_pc(board, device, path):
    before = board.register(8)
    frame = capture(device, path, 15)
    after = board.register(8)
    check_picture(frame)
    for shift, mask, name in ((32, 0xffffffff, "VGA"), (96, 0xffff, "HDMI")):
        if (before >> shift & mask) == (after >> shift & mask):
            raise IOError(f"{name} 帧计数停止")
    if (after >> 112, after >> 64 & 0xffffffff) != (before >> 112, before >> 64 & 0xffffffff):
        raise IOError("采集期间视频有溢出, 丢帧或缺行")
    return frame


def check_bars(image, left=0, width=1280):
    # 只量每条中间, 留出色度抽样和采集卡缩放造成的边界误差.
    for index, bits in enumerate([7, 6, 3, 2, 5, 4, 1, 0]):
        x = left + (2 * index + 1) * width // 16
        sample = ImageStat.Stat(image.crop((x - 32, 100, x + 32, 620)))
        expected = [255 * bool(bits & mask) for mask in (4, 2, 1)]
        print(index, [round(c, 1) for c in sample.mean], [round(c, 1) for c in sample.stddev])
        if max(abs(a-b) for a, b in zip(sample.mean, expected)) > 60 or max(sample.stddev) > 12:
            raise SystemExit(f"第 {index+1} 条颜色或噪声超标")
    print("HDMI OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--device", default="/dev/video0")
    parser.add_argument("--skip", type=int, default=15)
    parser.add_argument("--bars", action="store_true")
    args = parser.parse_args()
    frame = capture(args.device, args.file, args.skip)
    if args.bars:
        check_bars(frame)
    else:
        check_picture(frame)

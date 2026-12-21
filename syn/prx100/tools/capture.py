"""从 UVC 采集卡取一帧, 可选自动核对八色彩条."""

import argparse
import subprocess
from pathlib import Path

from PIL import Image, ImageStat


def capture(device, path, skip):
    subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "v4l2",
        "-input_format", "yuyv422", "-video_size", "1280x720", "-framerate", "30",
        "-i", device, "-vf", f"select=gte(n\\,{skip})", "-frames:v", "1", str(path)
    ], check=True, timeout=15)
    with Image.open(path) as image:
        return image.convert("RGB")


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
    elif max(ImageStat.Stat(frame).stddev) < 1:
        raise SystemExit("画面是纯色, 请检查信号和启动状态")

"""按客机自己写的 VGA 寄存器和显存还原文本, 16 色平面和 256 色画面."""
import struct

import numpy as np
from PIL import Image


def render_vbe(data):
    if len(data) < 16:
        raise ValueError("缺少 VBE 画面尺寸")
    width, height, depth = struct.unpack_from('<III', data, 4)
    modes = {8: 'P', 15: 'BGR;15', 16: 'BGR;16', 24: 'BGR', 32: 'BGRX'}
    if depth not in modes or not 0 < width <= 1600 or not 0 < height <= 1200:
        raise ValueError("VBE 模式超出范围")
    start = 784 if depth == 8 else 16
    if data[:4]==b'VBR1':
        if depth!=32 or len(data)<32:
            raise ValueError("缺少真彩色行信息")
        seq,top,n=struct.unpack_from('<QII',data,16)
        if not seq or not n or top+n>height:
            raise ValueError("真彩色快照没写完或行数不对")
        start=32
    if len(data) != start + width*height*((depth+7)//8):
        raise ValueError("VBE 快照长度不对")
    if depth == 8:
        image = Image.frombytes('P', (width, height), data[start:])
        image.putpalette(data[16:start])
        return image
    return Image.frombytes('RGB', (width, height), data[start:], 'raw', modes[depth])


def render(data):
    if len(data) != 263001 and data[:4] in (b'VBE1',b'VBR1'):
        return render_vbe(data)
    if len(data) != 263001:
        raise ValueError("VGA 快照长度不对")
    ram = np.frombuffer(data, np.uint8, 262144).reshape(4, 65536)
    regs = data[262144:]
    seq, crt, gfx, attr = regs[:8], regs[8:40], regs[40:56], regs[56:88]
    colors = np.frombuffer(regs, np.uint8, 768, 88).astype(np.uint16)
    dac = ((colors * 255 + 31) // 63).astype(np.uint8)
    pal = np.frombuffer(attr, np.uint8, 16) & 63
    if attr[16] & 128:
        pal = (pal & 15) | ((attr[20] & 3) << 4)
    pal |= (attr[20] & 12) << 4
    start = (crt[12] << 8) + crt[13]
    cols = crt[1]+1
    height = 1 + crt[18] + ((crt[7] & 2) << 7) + ((crt[7] & 64) << 3)
    step = crt[19]*2
    cell = (crt[9] & 31)+1
    if not step or cols > 160 or height > 1024:
        return Image.new("RGB", (640, 400))
    if not (gfx[6] & 1 or attr[16] & 1):
        # 字形放在平面 2, 每个槽固定占 32 字节, 行宽可以是 8 或 9 点.
        rows = (height+cell-1)//cell
        pos = (start + np.arange(rows)[:, None]*step + np.arange(cols)) & 65535
        chars = ram[0, pos]
        style = ram[1, pos]
        bank = ((seq[3] & 3)*16384 + (seq[3] & 16)*512)
        font = ram[2, bank:bank+8192].reshape(256, 32)[:, :cell]
        dots = np.unpackbits(font[chars][..., None], axis=-1)
        if not seq[1] & 1:
            extra = (chars >= 192) & (chars < 224) & bool(attr[16] & 4)
            dots = np.concatenate((dots, dots[..., -1:] * extra[..., None, None]), axis=-1)
        if not crt[10] & 32:
            cursor = (crt[14] << 8) + crt[15]
            dots[pos == cursor, crt[10] & 31:(crt[11] & 31)+1, :] = 1
        bg = (style >> 4) & (7 if attr[16] & 8 else 15)
        pixels = np.where(dots, style[..., None, None] & 15, bg[..., None, None])
        pixels = pixels.transpose(0, 2, 1, 3).reshape(rows*cell, -1)[:height]
        pixels = pal[pixels]
    else:
        # 低分辨率模式会重复扫描同一行. 保存原始分辨率, 浏览器再按 4:3 显示.
        height = max(1, height // (cell * (2 if crt[9] & 128 else 1)))
        pos = (start + np.arange(height)[:, None]*step + np.arange(cols)) & 65535
        if gfx[5] & 64:
            pixels = ram[:, pos].transpose(1, 2, 0).reshape(height, cols*4)
        else:
            pixels = np.zeros((height, cols*8), dtype=np.uint8)
            for i in range(4):
                if attr[18] & (1 << i):
                    pixels |= np.unpackbits(ram[i, pos], axis=1) << i
            pixels = pal[pixels]
    frame = Image.fromarray(pixels & regs[-1])
    frame.putpalette(dac.tobytes())
    return frame

"""美式键盘的第二套扫描码, 以及三字节 PS/2 鼠标包."""

import time


CODES = {
    "esc": 0x76, "backspace": 0x66, "tab": 0x0d, "enter": 0x5a, "space": 0x29,
    "shift": 0x12, "ctrl": 0x14, "alt": 0x11, "capslock": 0x58, "numlock": 0x77,
    "up": 0xe075, "down": 0xe072, "left": 0xe06b, "right": 0xe074, "home": 0xe06c,
    "end": 0xe069, "pgup": 0xe07d, "pgdn": 0xe07a, "insert": 0xe070,
    "delete": 0xe071, "del": 0xe071, "win": 0xe01f,
    "rshift": 0x59, "rctrl": 0xe014, "ralt": 0xe011, "rwin": 0xe027,
}
for letters, codes in [
    ("`1234567890-=", "0e 16 1e 26 25 2e 36 3d 3e 46 45 4e 55"),
    ("qwertyuiop[]\\", "15 1d 24 2d 2c 35 3c 43 44 4d 54 5b 5d"),
    ("asdfghjkl;'", "1c 1b 23 2b 34 33 3b 42 4b 4c 52"),
    ("zxcvbnm,./", "1a 22 21 2a 32 31 3a 41 49 4a"),
    (" \r\n\t\b", "29 5a 5a 0d 66"),
    ([f"f{n}" for n in range(1, 13)], "05 06 04 0c 03 0b 83 0a 01 09 78 07")
]:
    CODES.update(zip(letters, bytes.fromhex(codes), strict=True))
SHIFTED = dict(zip("~!@#$%^&*()_+{}|:\"<>?", "`1234567890-=[]\\;',./", strict=True))


def key_events(keys):
    codes = [CODES[key.lower()] for key in keys]
    for release in (False, True):
        for code in (reversed(codes) if release else codes):
            data = []
            if code > 255:
                data.append(0xe0)
            if release:
                data.append(0xf0)
            data.append(code & 255)
            yield data


def keycodes(keys):
    for data in key_events(keys):
        yield from data


def text_keys(text):
    for char in text:
        if char in SHIFTED:
            yield ["shift", SHIFTED[char]]
        elif "A" <= char <= "Z":
            yield ["shift", char]
        else:
            yield [char]


def mouse_packets(dx, dy, buttons):
    # 上位机向下为正, PS/2 向上为正. 拆开长距离移动以免触发溢出.
    dy = -dy
    while True:
        x = max(-127, min(127, dx))
        y = max(-127, min(127, dy))
        yield [8 | buttons | ((x < 0) << 4) | ((y < 0) << 5), x & 255, y & 255]
        dx -= x
        dy -= y
        if not dx and not dy:
            return


def send(board, data, mouse=False):
    deadline = time.monotonic() + 2
    for start in range(0, len(data), 8):
        while board.register(6) & (2 if mouse else 1):
            if time.monotonic() > deadline:
                raise TimeoutError("键鼠队列一直没空, 请检查客户机是否启用了设备")
            time.sleep(0.005)
        board.registers((6, value | (int(mouse) << 8)) for value in data[start:start+8])


def keyboard(board, chords, delay, hold=0):
    if delay < 0 or hold < 0:
        raise ValueError("按键时间不能为负")
    for chord in chords:
        try:
            # 有些老程序在收到按键后才查询修饰键. 给它一点时间再松开.
            if hold:
                for i, event in enumerate(key_events(chord)):
                    if i:
                        time.sleep(hold if i == len(chord) else 0.02)
                    send(board, event)
            else:
                send(board, list(keycodes(chord)))
        except KeyError as exc:
            raise ValueError(f"无法输入 {exc.args[0]!r}") from None
        time.sleep(delay)


def mouse(board, dx, dy, buttons=0, click=False):
    if not board.register(6) & 4:
        raise RuntimeError("客户机还没启用鼠标")
    for packet in mouse_packets(dx, dy, buttons):
        send(board, packet, True)
        time.sleep(0.015)
    if click:
        time.sleep(0.06)
        send(board, [8, 0, 0], True)

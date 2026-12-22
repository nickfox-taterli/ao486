package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"strings"
	"time"
)

// 左边用浏览器的物理键名. 同一份按键既能喂给 PS 的 8042, 也能交给 QEMU.
type key struct {
	first, second byte
	ext           bool
	name          string
}

var keys = map[string]key{
	"Escape": {1, 0x76, false, "esc"}, "Backspace": {14, 0x66, false, "backspace"},
	"Tab": {15, 0x0d, false, "tab"}, "Enter": {28, 0x5a, false, "ret"},
	"ControlLeft": {29, 0x14, false, "ctrl"}, "ControlRight": {29, 0x14, true, "ctrl_r"},
	"ShiftLeft": {42, 0x12, false, "shift"}, "ShiftRight": {54, 0x59, false, "shift_r"},
	"AltLeft": {56, 0x11, false, "alt"}, "AltRight": {56, 0x11, true, "alt_r"},
	"Space": {57, 0x29, false, "spc"}, "CapsLock": {58, 0x58, false, "caps_lock"},
	"NumLock": {69, 0x77, false, "num_lock"}, "ScrollLock": {70, 0x7e, false, "scroll_lock"},
	"Home": {71, 0x6c, true, "home"}, "ArrowUp": {72, 0x75, true, "up"},
	"PageUp": {73, 0x7d, true, "pgup"}, "ArrowLeft": {75, 0x6b, true, "left"},
	"ArrowRight": {77, 0x74, true, "right"}, "End": {79, 0x69, true, "end"},
	"ArrowDown": {80, 0x72, true, "down"}, "PageDown": {81, 0x7a, true, "pgdn"},
	"Insert": {82, 0x70, true, "insert"}, "Delete": {83, 0x71, true, "delete"},
	"MetaLeft": {91, 0x1f, true, "meta_l"}, "MetaRight": {92, 0x27, true, "meta_r"},
	"Backquote": {41, 0x0e, false, "grave_accent"}, "Minus": {12, 0x4e, false, "minus"},
	"Equal": {13, 0x55, false, "equal"}, "BracketLeft": {26, 0x54, false, "bracket_left"},
	"BracketRight": {27, 0x5b, false, "bracket_right"}, "Backslash": {43, 0x5d, false, "backslash"},
	"Semicolon": {39, 0x4c, false, "semicolon"}, "Quote": {40, 0x52, false, "apostrophe"},
	"Comma": {51, 0x41, false, "comma"}, "Period": {52, 0x49, false, "dot"}, "Slash": {53, 0x4a, false, "slash"},
	"NumpadEnter": {28, 0x5a, true, "kp_enter"}, "NumpadDivide": {53, 0x4a, true, "kp_divide"},
	"NumpadMultiply": {55, 0x7c, false, "kp_multiply"}, "NumpadSubtract": {74, 0x7b, false, "kp_subtract"},
	"NumpadAdd": {78, 0x79, false, "kp_add"}, "NumpadDecimal": {83, 0x71, false, "kp_decimal"},
}

func init() {
	row := func(prefix, s string, start byte, set2 []byte) {
		for i, c := range s {
			name := strings.ToLower(string(c))
			if prefix == "Numpad" {
				name = "kp_" + name
			}
			keys[prefix+string(c)] = key{start + byte(i), set2[i], false, name}
		}
	}
	row("Digit", "1234567890", 2, []byte{0x16, 0x1e, 0x26, 0x25, 0x2e, 0x36, 0x3d, 0x3e, 0x46, 0x45})
	row("Key", "QWERTYUIOP", 16, []byte{0x15, 0x1d, 0x24, 0x2d, 0x2c, 0x35, 0x3c, 0x43, 0x44, 0x4d})
	row("Key", "ASDFGHJKL", 30, []byte{0x1c, 0x1b, 0x23, 0x2b, 0x34, 0x33, 0x3b, 0x42, 0x4b})
	row("Key", "ZXCVBNM", 44, []byte{0x1a, 0x22, 0x21, 0x2a, 0x32, 0x31, 0x3a})
	row("Numpad", "789", 71, []byte{0x6c, 0x75, 0x7d})
	row("Numpad", "456", 75, []byte{0x6b, 0x73, 0x74})
	row("Numpad", "1230", 79, []byte{0x69, 0x72, 0x7a, 0x70})
	for i, v := range []byte{5, 6, 4, 12, 3, 11, 0x83, 10, 1, 9, 0x78, 7} {
		n := fmt.Sprintf("F%d", i+1)
		sc := 59 + i
		if i >= 10 {
			sc += 18
		}
		keys[n] = key{byte(sc), v, false, strings.ToLower(n)}
	}
}

type message = map[string]any
type monitor struct {
	net.Conn
	in  *json.Decoder
	out *json.Encoder
}

func connect(path string) (*monitor, error) {
	c, err := net.DialTimeout("unix", path, time.Second)
	if err != nil {
		return nil, err
	}
	m := &monitor{c, json.NewDecoder(c), json.NewEncoder(c)}
	m.SetDeadline(time.Now().Add(time.Second))
	var hello message
	if m.in.Decode(&hello) != nil || hello["QMP"] == nil {
		c.Close()
		return nil, errors.New("QMP 握手失败")
	}
	if err = m.send("qmp_capabilities", nil); err != nil {
		c.Close()
		return nil, err
	}
	return m, nil
}

func (m *monitor) send(name string, args message) error {
	_, err := m.call(name, args, 2*time.Second)
	return err
}

func (m *monitor) call(name string, args message, timeout time.Duration) (any, error) {
	cmd := message{"execute": name}
	if args != nil {
		cmd["arguments"] = args
	}
	m.SetDeadline(time.Now().Add(timeout))
	if err := m.out.Encode(cmd); err != nil {
		return nil, err
	}
	for {
		var reply message
		if err := m.in.Decode(&reply); err != nil {
			return nil, err
		}
		if v, ok := reply["error"]; ok {
			return nil, fmt.Errorf("QMP %v", v)
		}
		// 关机, 暂停等异步事件也走这个连接, 等真正的应答再返回.
		if v, ok := reply["return"]; ok {
			return v, nil
		}
	}
}

type event struct {
	Kind    string `json:"kind"`
	Code    string `json:"code"`
	X       int    `json:"x"`
	Y       int    `json:"y"`
	Buttons int    `json:"buttons"`
}
type controls struct {
	path    string
	tcg     bool
	qmp     *monitor
	pressed map[string]bool
	buttons int
}

func (c *controls) close() {
	if c.qmp != nil {
		c.qmp.Close()
		c.qmp = nil
	}
}
func (c *controls) key(e event) error {
	k := keys[e.Code]
	down := e.Kind == "down"
	if c.tcg {
		return c.inputs([]message{{"type": "key", "data": message{"down": down, "key": message{"type": "qcode", "data": k.name}}}})
	}
	var flag byte
	if k.ext {
		flag = 2
	}
	if !down {
		flag++
	}
	return c.pl([]byte{'K', k.first, k.second, flag})
}
func (c *controls) mouse(e event) error {
	if !c.tcg {
		return c.pl([]byte{'M', byte(e.X), byte(e.Y), byte(e.Buttons)})
	}
	var moves []message
	for i, b := range []string{"left", "right", "middle"} {
		if (c.buttons^e.Buttons)&(1<<i) != 0 {
			moves = append(moves, message{"type": "btn", "data": message{"button": b, "down": e.Buttons&(1<<i) != 0}})
		}
	}
	for i, v := range []int{e.X, e.Y} {
		if v != 0 {
			moves = append(moves, message{"type": "rel", "data": message{"axis": []string{"x", "y"}[i], "value": v}})
		}
	}
	if len(moves) == 0 {
		return nil
	}
	return c.inputs(moves)
}
func (c *controls) inputs(events []message) error {
	return c.command("input-send-event", message{"events": events})
}

func (c *controls) command(name string, args message) error {
	if c.qmp == nil {
		m, err := connect(c.path)
		if err != nil {
			return err
		}
		c.qmp = m
	}
	if err := c.qmp.send(name, args); err != nil {
		c.close()
		return err
	}
	return nil
}
func (c *controls) pl(data []byte) error {
	socket, err := net.DialTimeout("unixgram", c.path, time.Second)
	if err != nil {
		return err
	}
	defer socket.Close()
	socket.SetWriteDeadline(time.Now().Add(300 * time.Millisecond))
	_, err = socket.Write(data)
	return err
}

// 工具栏的组合键一次交给 QEMU, 由虚拟机时钟决定何时抬起.
func (c *controls) combo(codes []string) error {
	if c.tcg {
		var v []message
		for _, code := range codes {
			v = append(v, message{"type": "qcode", "data": keys[code].name})
		}
		return c.command("send-key", message{"keys": v, "hold-time": 150})
	}
	var batch []event
	for _, k := range codes {
		batch = append(batch, event{Kind: "down", Code: k})
	}
	for i := len(codes) - 1; i >= 0; i-- {
		batch = append(batch, event{Kind: "up", Code: codes[i]})
	}
	return c.events(batch)
}

func (c *controls) events(batch []event) error {
	if len(batch) > 64 {
		return errors.New("一次最多送 64 个事件")
	}
	for _, e := range batch {
		switch e.Kind {
		case "reset":
		case "combo":
			codes := strings.Fields(e.Code)
			if len(codes) < 1 || len(codes) > 4 || len(batch) != 1 {
				return errors.New("请单独发送一组 1 到 4 键的组合键")
			}
			for _, k := range codes {
				if _, ok := keys[k]; !ok {
					return errors.New("按键不在键盘表里")
				}
			}
		case "down", "up":
			if _, ok := keys[e.Code]; !ok {
				return errors.New("按键不在键盘表里")
			}
		case "mouse":
			if e.X < -127 || e.Y < -127 || e.X > 127 || e.Y > 127 || e.Buttons < 0 || e.Buttons > 7 {
				return errors.New("鼠标增量越界")
			}
		default:
			return errors.New("不认识这个事件")
		}
	}
	if c.pressed == nil {
		c.pressed = make(map[string]bool)
	}
	for _, e := range batch {
		switch e.Kind {
		case "combo":
			return c.combo(strings.Fields(e.Code))
		case "down", "up":
			if err := c.key(e); err != nil {
				return err
			}
			if e.Kind == "down" {
				c.pressed[e.Code] = true
			} else {
				delete(c.pressed, e.Code)
			}
		case "mouse":
			if err := c.mouse(e); err != nil {
				return err
			}
			c.buttons = e.Buttons
		case "reset":
			// 浏览器失去焦点时, 松开先前按住的组合键和鼠标.
			for k := range c.pressed {
				if err := c.key(event{Kind: "up", Code: k}); err != nil {
					return err
				}
				delete(c.pressed, k)
			}
			if c.buttons != 0 {
				if err := c.mouse(event{}); err != nil {
					return err
				}
				c.buttons = 0
			}
		}
	}
	return nil
}

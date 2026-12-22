package main

import (
	"errors"
	"strings"
	"time"
)

// 手机没有固定的键位, 把文字按美式键盘拆成按键. 两种处理器都走客机自己的键盘.
func keycodes(ch byte) []string {
	switch {
	case 'a' <= ch && ch <= 'z':
		return []string{"Key" + string(ch-'a'+'A')}
	case 'A' <= ch && ch <= 'Z':
		return []string{"ShiftLeft", "Key" + string(ch)}
	case ch == ' ':
		return []string{"Space"}
	case ch == '\n':
		return []string{"Enter"}
	case ch == '\t':
		return []string{"Tab"}
	}
	const normal = "1234567890`-=[]\\;',./"
	const upper = "!@#$%^&*()~_+{}|:\"<>?"
	punctuation := []string{"Backquote", "Minus", "Equal", "BracketLeft", "BracketRight", "Backslash", "Semicolon", "Quote", "Comma", "Period", "Slash"}
	i := strings.IndexByte(normal, ch)
	var out []string
	if i < 0 {
		i = strings.IndexByte(upper, ch)
		if i < 0 {
			return nil
		}
		out = append(out, "ShiftLeft")
	}
	if i < 10 {
		return append(out, "Digit"+string(normal[i]))
	}
	return append(out, punctuation[i-10])
}

// 组合键先按修饰键, 再按主键. 键盘控制器和 Win95 都要留点时间消化上一拍.
func (c *controls) stroke(codes []string, gap time.Duration) (err error) {
	if len(c.pressed) != 0 {
		return errors.New("请先松开按住的键")
	}
	defer func() {
		if err != nil {
			_ = c.events([]event{{Kind: "reset"}})
		}
	}()
	for _, k := range codes {
		if err = c.events([]event{{Kind: "down", Code: k}}); err != nil {
			return
		}
		time.Sleep(gap)
	}
	for i := len(codes) - 1; i >= 0; i-- {
		if err = c.events([]event{{Kind: "up", Code: codes[i]}}); err != nil {
			return
		}
		time.Sleep(gap)
	}
	return nil
}

func (c *controls) typeText(text string) error {
	// 提前查完这一段, 遇到不认识的字符就整段退回.
	if len(text) < 1 || len(text) > 16 {
		return errors.New("每段文字应为 1 到 16 个字符")
	}
	for i := range text {
		if keycodes(text[i]) == nil {
			return errors.New("只支持英文键盘的可打印字符, 换行和 Tab")
		}
	}
	for i := range text {
		if err := c.stroke(keycodes(text[i]), 22*time.Millisecond); err != nil {
			return err
		}
	}
	return nil
}

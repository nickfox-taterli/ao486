package main

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

func bandFile(w, h int, seq uint64, top, n int) []byte {
	data := make([]byte, 32+w*h*4)
	copy(data, "VBR1")
	le.PutUint32(data[4:], uint32(w))
	le.PutUint32(data[8:], uint32(h))
	le.PutUint32(data[12:], 32)
	le.PutUint64(data[16:], seq)
	le.PutUint32(data[24:], uint32(top))
	le.PutUint32(data[28:], uint32(n))
	return data
}

func TestBands(t *testing.T) {
	var s screen
	var b bandReader
	path := filepath.Join(t.TempDir(), "vga")
	send := func(data []byte) error {
		if err := os.WriteFile(path, data, 0600); err != nil {
			t.Fatal(err)
		}
		return b.read(path, &s)
	}
	const w = 71
	f := bandFile(w, 65, 88, 31, 2)
	f[32] = 91
	if err := send(f); err != nil {
		t.Fatal(err)
	}
	a, first := s.snapshot()
	if !bytes.Equal(a.data, f[32:]) {
		t.Fatal("第一次没读到整屏")
	}
	// 窗口不是整块大小, 更新又刚好碰到两排的边界.
	le.PutUint64(f[16:], 89)
	pos := func(x, y int) int { return 32 + 4*(y*w+x) }
	f[pos(40, 31)] = 25
	f[pos(70, 32)] = 45
	if err := send(f); err != nil {
		t.Fatal(err)
	}
	next, second := s.snapshot()
	if second == first || !bytes.Equal(next.data, f[32:]) || a.data[pos(40, 31)-32] != 0 {
		t.Fatal("第二次更新不对, 或上次的截图变了")
	}
	pkt := s.packet(first)
	if !bytes.Equal(pkt[8:], rect(rect(nil, next, 32, 0, 32, 32), next, 64, 32, 7, 32)) {
		t.Fatal("没有只发改动的两个块")
	}
	le.PutUint64(f[16:], 90)
	if err := send(f); err != nil || s.packet(second) != nil {
		t.Fatal("相同内容又发了一次")
	}
	le.PutUint64(f[16:], 91)
	f[pos(70, 32)] = 48
	if err := send(f); err != nil || next.data[pos(70, 32)-32] != 45 {
		t.Fatal("读者拿到的旧帧被改写了")
	}
	// 中间漏一帧时不能只读取最新的两行.
	le.PutUint64(f[16:], 93)
	f[32] = 19
	if err := send(f); err != nil {
		t.Fatal(err)
	}
	all, _ := s.snapshot()
	if !bytes.Equal(all.data, f[32:]) {
		t.Fatal("漏帧后没补齐")
	}
	for _, bad := range [][]byte{f[:18], f[:len(f)-1], bandFile(8, 9, 0, 0, 1), bandFile(8, 9, 3, 8, 2), bandFile(8, 9, 3, 8, 0)} {
		if send(bad) == nil {
			t.Fatal("接收了错误的长度, 序号或行范围")
		}
	}
	if err := send(bandFile(10, 7, 94, 1, 3)); err != nil {
		t.Fatal(err)
	}
	// 旧版 VBE1 快照和小于 32 字节的窗口仍能读.
	legacy := bandFile(1, 1, 1, 0, 1)[:20]
	copy(legacy, "VBE1")
	if err := send(legacy); err != nil {
		t.Fatal(err)
	}
	if w, h, _ := s.dimensions(); w != 1 || h != 1 || b.seq != 0 {
		t.Fatal("旧格式切换失败")
	}
}

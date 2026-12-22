package main

import (
	"bytes"
	"testing"
)

func TestRFB(t *testing.T) {
	init := append([]byte("RFB 003.008\n"), 1, 1, 0, 0, 0, 0, 0, 4, 0, 3)
	init = append(init, make([]byte, 20)...)
	var response bytes.Buffer
	f, err := handshake(bytes.NewReader(init), &response)
	if err != nil || f.w != 4 || f.h != 3 || response.Len() != 46 {
		t.Fatal(err, f, response.Bytes())
	}
	b := []byte{2, 3, 0, 0, 0, 0, 0, 0, 1, 42, 0, 0, 0, 1, 0, 3, 0, 2, 0, 1, 0, 1, 0, 0, 0, 0, 12, 34, 56, 0}
	var s screen
	g := rfbReader{frame: f}
	if err = g.send(&s, true); err != nil {
		t.Fatal(err)
	}
	first, seq := s.snapshot()
	resize, err := g.update(bytes.NewReader(b))
	if err != nil || resize || g.data[44] != 12 || first.data[44] != 0 || g.top != 2 || g.bottom != 3 {
		t.Fatal(err, "右下角矩形没有单独更新")
	}
	if err = g.send(&s, false); err != nil {
		t.Fatal(err)
	}
	sent, next := s.snapshot()
	if seq == next || sent.data[44] != 12 || first.data[44] != 0 {
		t.Fatal("没有隔离新旧帧")
	}
	for i := 0; i < len(b); i++ {
		if _, err = g.update(bytes.NewReader(b[:i])); err == nil {
			t.Fatal("漏查短包", i)
		}
	}
	b[15] = 4
	if _, err = g.update(bytes.NewReader(b)); err == nil {
		t.Fatal("漏查越界")
	}
	b = []byte{0, 0, 0, 1, 0, 0, 0, 0, 4, 0, 3, 0, 255, 255, 255, 33}
	resize, err = g.update(bytes.NewReader(b))
	if err != nil || !resize || g.w != 1024 || g.h != 768 {
		t.Fatal(err, resize, g.w, g.h)
	}
}

func TestRFBRows(t *testing.T) {
	var s screen
	initial, err := size(71, 65)
	if err != nil {
		t.Fatal(err)
	}
	f := rfbReader{frame: initial}
	if err = f.send(&s, true); err != nil {
		t.Fatal(err)
	}
	older, seq := s.snapshot()
	// 后发的矩形在上面. 中间的空行和没动的左上角都要保持原样.
	b := []byte{0, 0, 0, 2, 0, 70, 0, 64, 0, 1, 0, 1, 0, 0, 0, 0, 3, 4, 5, 6, 0, 39, 0, 31, 0, 1, 0, 1, 0, 0, 0, 0, 8, 7, 6, 5}
	if resize, err := f.update(bytes.NewReader(b)); err != nil || resize || f.top != 31 || f.bottom != 65 {
		t.Fatal(resize, err, f.top, f.bottom)
	}
	if err = f.send(&s, false); err != nil {
		t.Fatal(err)
	}
	updated, next := s.snapshot()
	last := len(updated.data) - 4
	if next != seq+1 || older.data[last] != 0 || updated.data[last] != 3 || updated.data[(71*31+39)*4] != 8 {
		t.Fatal("两块应在同一帧交出")
	}
	pkt := s.packet(seq)
	if !bytes.Equal(pkt[8:], rect(rect(nil, updated, 32, 0, 32, 32), updated, 64, 64, 7, 1)) {
		t.Fatal("矩形外的块也发出去了")
	}
	if _, err = f.update(bytes.NewReader([]byte{0, 0, 0, 0})); err != nil || f.send(&s, false) != nil || s.packet(next) != nil {
		t.Fatal("空更新不能推进帧号")
	}
	b[16] = 55
	if _, err = f.update(bytes.NewReader(b[:len(b)-1])); err == nil {
		t.Fatal("少一个字节也收下了")
	}
	current, after := s.snapshot()
	if after != next || current.data[last] != 3 || updated.data[last] != 3 {
		t.Fatal("半帧污染了上次的画面")
	}
}

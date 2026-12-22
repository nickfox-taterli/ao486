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
	g, resize, err := update(bytes.NewReader(b), f)
	if err != nil || resize || g.data[44] != 12 || f.data[44] != 0 {
		t.Fatal(err, "右下角矩形没有单独更新")
	}
	for i := 0; i < len(b); i++ {
		if _, _, err = update(bytes.NewReader(b[:i]), f); err == nil {
			t.Fatal("漏查短包", i)
		}
	}
	b[15] = 4
	if _, _, err = update(bytes.NewReader(b), f); err == nil {
		t.Fatal("漏查越界")
	}
	b = []byte{0, 0, 0, 1, 0, 0, 0, 0, 4, 0, 3, 0, 255, 255, 255, 33}
	g, resize, err = update(bytes.NewReader(b), f)
	if err != nil || !resize || g.w != 1024 || g.h != 768 {
		t.Fatal(err, resize, g.w, g.h)
	}
}

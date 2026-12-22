package main

import (
	"bytes"
	"net"
	"path/filepath"
	"testing"
	"time"
)

func TestInput(t *testing.T) {
	sock := filepath.Join(t.TempDir(), "input")
	srv, err := net.ListenUnixgram("unixgram", &net.UnixAddr{Name: sock, Net: "unixgram"})
	if err != nil {
		t.Fatal(err)
	}
	defer srv.Close()
	c := controls{path: sock}
	batch := []event{{Kind: "down", Code: "ControlRight"}, {Kind: "mouse", X: -10, Y: 35, Buttons: 1}, {Kind: "reset"}}
	if err = c.events(append(batch, event{Kind: "down", Code: "unknown"})); err == nil {
		t.Fatal("漏了无效事件")
	}
	if err = c.events(batch); err != nil {
		t.Fatal(err)
	}
	srv.SetReadDeadline(time.Now().Add(time.Second))
	for _, expected := range [][]byte{{'K', 29, 20, 2}, {'M', 246, 35, 1}, {'K', 29, 20, 3}, {'M', 0, 0, 0}} {
		buf := make([]byte, 16)
		n, err := srv.Read(buf)
		if err != nil || !bytes.Equal(buf[:n], expected) {
			t.Fatal(buf[:n], err)
		}
	}
	if c.buttons != 0 || len(c.pressed) != 0 {
		t.Fatal("仍有按键未松开")
	}
}

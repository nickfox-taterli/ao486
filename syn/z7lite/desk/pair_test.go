package main

import (
	"bytes"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestPairStream(t *testing.T) {
	// 让请求体分两次进来. 客机再发出完整的 64 KiB 二进制数据.
	client, peer := net.Pipe()
	guest, server := net.Pipe()
	defer client.Close()
	defer server.Close()
	deadline := time.Now().Add(3 * time.Second)
	client.SetDeadline(deadline)
	server.SetDeadline(deadline)
	done := make(chan error, 1)
	go func() {
		defer peer.Close()
		defer guest.Close()
		done <- transfer(peer, guest, []byte("abc"))
	}()
	reply := bytes.Repeat([]byte{0, 9, 255, 1}, 16384)
	go func() {
		defer server.Close()
		var buf [6]byte
		if _, err := io.ReadFull(server, buf[:]); err == nil && string(buf[:]) == "abcdef" {
			server.Write(reply)
		}
	}()
	if _, err := client.Write([]byte("def")); err != nil {
		t.Fatal(err)
	}
	data, err := io.ReadAll(client)
	if e := <-done; err != nil || e != nil || !bytes.Equal(data, reply) {
		t.Fatal(len(data), err, e)
	}
}

func TestPairLinks(t *testing.T) {
	page := localLinks([]byte(`<a href="http://127.0.0.1:7010/">fetch('/'+path);location.hash!=='#hdmi'`))
	if string(page) != `<a href="/">fetch('./'+path);true` {
		t.Fatal(string(page))
	}
	for _, s := range []string{"/pair/", "/pair/probe/00000000", "/pair/block/ABCD1234"} {
		if !pairPath.MatchString(s) {
			t.Fatal(s)
		}
	}
	m := new(manager)
	handler := m.routes()
	for _, s := range []string{"/pair/status", "/pair/block/1", "/pair/http://other/", "/pair/probe/ffffffff0"} {
		if pairPath.MatchString(s) {
			t.Fatal(s)
		}
	}
	for _, s := range []string{"/pair/", "/probe/abcd1234", "/guest/"} {
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, httptest.NewRequest(http.MethodGet, s, nil))
		if w.Code != 404 {
			t.Fatal(s, w.Code)
		}
	}
	for _, s := range []string{"boot", "snapshot", "input"} {
		w := httptest.NewRecorder()
		r := httptest.NewRequest("POST", "/api/"+s, strings.NewReader("{}"))
		r.Header.Set("Origin", "http://elsewhere.invalid")
		r.Header.Set("Content-Type", "application/json")
		handler.ServeHTTP(w, r)
		if w.Code != 403 {
			t.Fatal(s, w.Code)
		}
	}
}

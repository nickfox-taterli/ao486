package main

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"os"
	"slices"
	"strings"
	"testing"
)

func TestLabProfiles(t *testing.T) {
	cfg := config{state: "/tmp/a9", cache: 128}
	var seen []string
	for _, p := range cfg.catalog() {
		if p.Mode != "lab" {
			continue
		}
		if p.Web || p.CanSave || p.Memory != 128 {
			t.Fatal(p)
		}
		seen = append(seen, p.ID)
		files := []string{"/tmp/a9/lab.img", "lab-128.az7"}
		if p.CPU == "tcg" {
			files = []string{"file=/tmp/a9/lab.img,if=ide,format=raw,snapshot=on", "bzImage", "lab.cpio.gz", "none"}
		}
		for _, name := range files {
			if !slices.Contains(p.args, name) {
				t.Fatal(p.args)
			}
		}
	}
	if !slices.Equal(seen, []string{"pl-lab", "tcg-lab"}) {
		t.Fatal(seen)
	}
}

func TestLabProtocol(t *testing.T) {
	dir := t.TempDir()
	if err := newLabDisk(dir); err != nil {
		t.Fatal(err)
	}
	if err := newLabDisk(dir); err == nil {
		t.Fatal("新建覆盖了正在用的盘")
	}
	g := &guest{id: 18, profile: profile{Mode: "linux"}, done: make(chan struct{})}
	m := &manager{current: g, cfg: config{state: dir}}
	routes := m.routes()
	ask := func(id int, code string, want int) {
		t.Helper()
		data, _ := json.Marshal(message{"id": id, "code": code})
		r := httptest.NewRequest("POST", "/api/source", bytes.NewBuffer(data))
		r.Header.Set("Content-Type", "application/json")
		w := httptest.NewRecorder()
		routes.ServeHTTP(w, r)
		if w.Code != want {
			t.Fatal(w.Code, w.Body.String())
		}
	}
	ask(18, "main", 409)
	g.Mode = "lab"
	ask(18, "main", 409)
	g.lab.receive("LAB READY\r\n")
	for _, s := range []string{" ", "x\x00", strings.Repeat("汉", 2731)} {
		ask(18, s, 409)
	}
	ask(17, "wrong", 409)
	demo, err := assets.ReadFile("examples/queens.c")
	if err != nil {
		t.Fatal(err)
	}
	ask(18, string(demo), 200)
	ask(18, "second", 409)
	raw, err := os.ReadFile(dir + "/lab.img")
	if err != nil {
		t.Fatal(err)
	}
	if len(raw) != 2<<20 || !bytes.Equal(demo, raw[labOffset+512:labOffset+512+len(demo)]) {
		t.Fatal("源码不对")
	}
	for i, x := range []uint32{0x4343375a, 1, uint32(len(demo)), 0xda586b22} {
		if binary.LittleEndian.Uint32(raw[labOffset+i*4:]) != x {
			t.Fatal("头部不对", i)
		}
	}
	part := fmt.Sprintf("LAB START 1 da586b22 %d\r\n| LAB DONE 1 da586b22 0 0 1 2 9\r\n", len(demo))
	part += "LAB DONE 2 da586b22 0 0 2 3 10\r\nLAB DONE 1 12345678 0 0 1 2 3\n"
	part += "| N=11\nLAB DONE 1 da586b22 0 0 144 32 20424"
	g.lab.receive(part)
	if !g.lab.Busy {
		t.Fatal("取了程序伪造的结果, 旧结果或未完整的一行")
	}
	g.lab.receive(part + "\r\n")
	if g.lab.Busy || g.lab.BuildMS != 144 || g.lab.RunMS != 32 || g.lab.Size != 20424 || !strings.HasSuffix(g.lab.Output, "N=11\n") {
		t.Fatal(g.lab)
	}
	ask(18, strings.Repeat("<", 8192), 200)
	close(g.done)
	ask(18, "wrong", 409)
}

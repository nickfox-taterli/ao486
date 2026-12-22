package main

import (
	"encoding/binary"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"testing"
)

func TestBridge(t *testing.T) {
	dir := t.TempDir()
	g := &guest{cmd: &exec.Cmd{Process: &os.Process{Pid: 42}}, done: make(chan struct{}), profile: profile{Memory: 128}}
	path := filepath.Join(dir, "meters")
	b := make([]byte, 32)
	for i, v := range []uint32{0x3031375a, 42, 52631578, 1, 1024, 14, 15, 0} {
		binary.LittleEndian.PutUint32(b[i*4:], v)
	}
	write := func(data []byte) {
		if err := os.WriteFile(path, data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	write(b)
	got := ioStatus(dir, g)
	if got["exchanges"] != uint32(1024) || got["http"] != uint32(1) || got["tx"] != uint32(15) || got["run"] != true {
		t.Fatal(got)
	}
	for _, i := range []int{0, 4, 12} {
		b[i] ^= 4
		write(b)
		if ioStatus(dir, g) != nil {
			t.Fatal("签名, PID 或就绪标志不对", i)
		}
		b[i] ^= 4
	}
	write(b[:31])
	if ioStatus(dir, g) != nil {
		t.Fatal("文件不完整")
	}
}

func TestPortOptions(t *testing.T) {
	for _, ports := range []bool{false, true} {
		cfg := config{state: "/tmp/z7", cache: 32, ports: ports}
		n := 0
		for _, p := range cfg.catalog() {
			isIO := slices.Contains(p.args, "z7-io,stats=/tmp/z7/meters")
			if isIO != (ports && p.Web && p.CPU == "tcg") {
				t.Fatal(p.ID)
			}
			if isIO {
				n++
				if p.Mode == "net" && !slices.Contains(p.args, "net/bzImage") {
					t.Fatal("缺少联网内核")
				}
				if !slices.Contains(p.args, "ne2k_isa,iobase=0x300,irq=10,netdev=n,mac=02:48:60:70:10:01") {
					t.Fatal("网卡配置不同")
				}
			}
		}
		if ports && n != 2 || !ports && n != 0 {
			t.Fatal("联网启动项数量不符", n)
		}
	}
}

func TestRowsOption(t *testing.T) {
	for _, rows := range []bool{false, true} {
		cfg := config{ports: true, rows: rows, state: "/tmp/z7"}
		n := 0
		for _, p := range cfg.catalog() {
			if slices.Contains(p.args, "z7-io,rows=on,stats=/tmp/z7/meters") != (p.Mode == "coop" && p.CPU == "tcg") {
				t.Fatal(p.ID)
			}
			if p.Mode == "coop" {
				n++
				if p.Web || p.Disk != "coop.img" || !p.drawing() || p.Memory != 128 {
					t.Fatal(p)
				}
			}
		}
		if rows && n != 2 || !rows && n != 1 {
			t.Fatal("协同启动项数量不符", n)
		}
	}
}

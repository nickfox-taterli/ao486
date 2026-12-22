package main

import (
	"encoding/json"
	"net"
	"os"
	"path/filepath"
	"testing"
)

func TestResumeState(t *testing.T) {
	if !hasISAState([]byte(`{"isa-vga":{"Description":{"name":"vga-isa"}}}`)) {
		t.Fatal("漏掉新格式")
	}
	for _, v := range []string{`{"isa-vga":{"Description":{"name":"vga"}}}`, `{"vga":{"Description":{"name":"vga-isa"}}}`, `{}`, `{`} {
		if hasISAState([]byte(v)) {
			t.Fatalf("误认旧格式, %s", v)
		}
	}
	root := t.TempDir()
	disk := filepath.Join(root, "disk.img")
	qemu := filepath.Join(root, "qemu-system-i386")
	t.Setenv("PATH", root)
	put := func(p, v string) {
		if err := os.WriteFile(p, []byte(v), 0700); err != nil {
			t.Fatal(err)
		}
	}
	put(qemu, "qemu")
	if savedDisk(disk) != "" {
		t.Fatal("底盘缺失不能恢复")
	}
	put(disk, "old")
	first := savedDisk(disk)
	if first == "" || first != savedDisk(disk) {
		t.Fatal(first)
	}
	put(disk, "newer")
	second := savedDisk(disk)
	put(qemu, "qemu-2")
	if first == second || second == savedDisk(disk) {
		t.Fatal("换过底盘或 QEMU 要重新保存")
	}
}

func TestSaveResponse(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("PATH", dir)
	raw := filepath.Join(dir, "win95.img")
	for _, f := range []string{raw, filepath.Join(dir, "qemu-system-i386")} {
		if err := os.WriteFile(f, []byte("demo"), 0700); err != nil {
			t.Fatal(err)
		}
	}
	for _, reply := range []string{"", "savevm failed"} {
		a, b := net.Pipe()
		q := &monitor{a, json.NewDecoder(a), json.NewEncoder(a)}
		g := &guest{profile: profile{CanSave: true, Disk: raw}, work: "work", target: savedDisk(raw), input: controls{tcg: true, qmp: q}, done: make(chan struct{})}
		finished := make(chan bool, 1)
		go func() {
			defer b.Close()
			in, out := json.NewDecoder(b), json.NewEncoder(b)
			list := []string{"stop", "human-monitor-command"}
			if reply != "" {
				list = append(list, "cont")
			}
			for _, want := range list {
				var cmd message
				if in.Decode(&cmd) != nil || cmd["execute"] != want {
					finished <- false
					return
				}
				var value any = message{}
				if want == "human-monitor-command" {
					if cmd["arguments"].(message)["command-line"] != "savevm desktop" {
						finished <- false
						return
					}
					value = reply
				} else if want == "stop" {
					out.Encode(message{"event": "STOP"})
				}
				if out.Encode(message{"return": value}) != nil {
					finished <- false
					return
				}
			}
			finished <- true
		}()
		err := g.saveVM()
		a.Close()
		if !<-finished || g.keep != (reply == "") || (err == nil) != g.keep {
			t.Fatal("保存结果不对", reply, g.keep, err)
		}
	}
}

func TestStaleSave(t *testing.T) {
	g := &guest{id: 15, done: make(chan struct{})}
	m := &manager{current: g}
	if m.snapshot(12) == nil || m.snapshot(15) == nil || m.change("stop", 14) == nil {
		t.Fatal("拒绝已经切换的会话和不可保存的客机")
	}
}

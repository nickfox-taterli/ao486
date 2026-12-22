package main

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func report(vendor string) string {
	b := "CPUID " + vendor + "\r\nAO486 BENCH 1   /   PIT 1193182 Hz\r\nGO\r\n"
	for i := 1; i <= 5; i++ {
		b += fmt.Sprintf("RUN %d  %10d%10d%10d%10d%10d\r\n", i, i*1000, 11000, 3600, 16230, 3920)
	}
	return b + "\r\nTOTAL      200000\r\n\r\nAO486 BENCH PASS\r\n"
}

const raceLog = "log\nRACE START\r\nRACE ALU\r\nlog\nRACE MEMORY\r\nRACE DISK\r\nRACE RGB\r\nRACE END\r\nRACE DATA GeniuneAO486 1111 4 130572 1024 768 32 1231 702 740 98 1111\r\nRACE PASS\r\n"

func TestBench(t *testing.T) {
	raw := report("GenuineIntel")
	a, total, err := pitValues(raw, "GenuineIntel")
	if err != nil || len(a) != 5 || a[0] < 2.51 || a[0] > 2.52 || total < 167 || total > 168 {
		t.Fatal(a, total, err)
	}
	for _, pair := range [][2]string{{"RUN 2", "RUN 4"}, {"GenuineIntel", "GeniuneAO486"}, {"200000", "150000"}, {"PASS", "FAIL"}, {"11000", "    0"}, {"GO", "GO\r\nGO"}} {
		if _, _, err := pitValues(strings.Replace(raw, pair[0], pair[1], 1), "GenuineIntel"); err == nil {
			t.Fatal(pair)
		}
	}
	b, err := winValues(raceLog, "GeniuneAO486")
	if err != nil || len(b) != 4 || b[1] != 702 || b[3] != 98 {
		t.Fatal(b, err)
	}
	for _, pair := range [][2]string{{" 4 ", " 6 "}, {"130572", "32768"}, {" 32 ", " 16 "}, {"PASS", "FAIL"}, {"END", "ALU"}, {"1231", "-73"}, {"GeniuneAO486", "GenuineIntel"}} {
		if _, err := winValues(strings.Replace(raceLog, pair[0], pair[1], 1), "GeniuneAO486"); err == nil {
			t.Fatal(pair)
		}
	}
}

func TestBenchWatch(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "log")
	g := &guest{id: 1, profile: profile{ID: "pl-test", CPU: "pl", Mode: "test"}, started: time.Now()}
	m := &manager{cfg: config{state: dir}, current: g}
	a, b, _ := strings.Cut(raceLog, "RACE ALU")
	if err := os.WriteFile(path, []byte(a), 0600); err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	done := make(chan struct{})
	go func() { m.observe(ctx, g); close(done) }()
	time.Sleep(200 * time.Millisecond)
	f, err := os.OpenFile(path, os.O_APPEND|os.O_WRONLY, 0600)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = f.WriteString("RACE ALU" + b); err != nil {
		t.Fatal(err)
	}
	f.Close()
	<-done
	got := m.scores["pl-test"]
	if m.benchError != "" || got.Boot <= 0 || got.Total <= got.Boot || got.ID != 1 {
		t.Fatal(m.benchError, got)
	}
	m.current = &guest{id: 2}
	m.record(g, score{}, nil)
	if m.scores["pl-test"].ID != 1 {
		t.Fatal("旧会话覆盖了成绩")
	}
}

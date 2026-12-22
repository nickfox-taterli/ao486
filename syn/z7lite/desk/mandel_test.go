package main

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"strings"
	"testing"
	"time"
)

func TestDrawing(t *testing.T) {
	var r struct{ Steps []int }
	if err := json.Unmarshal(mandelReference, &r); err != nil {
		t.Fatal(err)
	}
	raw := "RACE START\r\nRACE DRAW\r\n"
	for i, steps := range r.Steps {
		raw += fmt.Sprintf("RACE ROW%d %d %d\r\n", (i+1)*16, steps, (i+1)*500)
	}
	raw += "RACE DATA GenuineIntel 1111 4 130572 1024 768 192 199\r\nRACE PASS\r\n"
	items, x, y, rgb, err := mandelValues(raw, "GenuineIntel", 12*time.Second)
	if err != nil || x != 192 || y != 199 || len(rgb) != 64 || fmt.Sprint(items) != "[3000 6000 9000 12000]" {
		t.Fatal(items, x, y, rgb, err)
	}
	for _, replace := range [][2]string{{"ROW16 ", "ROW32 "}, {"41523655", "41523656"}, {"3500", "301"}, {"192 199", "192 385"}, {"GenuineIntel", "GeniuneAO486"}, {"DRAW", "START"}, {"PASS", "FAIL"}} {
		if _, _, _, _, err := mandelValues(strings.Replace(raw, replace[0], replace[1], 1), "GenuineIntel", 12*time.Second); err == nil {
			t.Fatal(replace)
		}
	}
	if _, _, _, _, err := mandelValues(raw, "GenuineIntel", 8*time.Second); err == nil {
		t.Fatal("计时偏差过大")
	}
}

func TestMandelRGB(t *testing.T) {
	f := frame{w: 1024, h: 768, data: make([]byte, 1024*768*4)}
	p := (199*1024 + 192) * 4
	f.data[p], f.data[p+1], f.data[p+2], f.data[p+3] = 10, 11, 12, 13
	raw := make([]byte, 640*384*3)
	raw[0], raw[1], raw[2] = 12, 11, 10
	want := fmt.Sprintf("%x", sha256.Sum256(raw))
	if f.mandelRGB(192, 199) != want || f.mandelRGB(193, 199) == want || f.mandelRGB(-1, 0) != "" {
		t.Fatal("没有按窗口位置从 BGRX 还原 RGB")
	}
	f.data[(582*1024+831)*4+2] = 1
	if f.mandelRGB(192, 199) == want {
		t.Fatal("漏掉了最后一个像素")
	}
}

func TestCooperation(t *testing.T) {
	for cpu, unit := range map[string]string{"tcg": "PL", "pl": "A9"} {
		msg := "COOP " + unit + " 384 245760\r\n"
		plain := "日志\nRACE START\r\n"
		marks, err := drawMarks(plain+msg, cpu, true)
		if err != nil || len(marks) != 2 || marks[1]+"\r\n" != msg {
			t.Fatal(marks, err)
		}
		if _, err = drawMarks(plain+msg, cpu, false); err == nil {
			t.Fatal("协同结果记到纯 CPU 项了")
		}
		for _, bad := range []string{plain, msg + msg, strings.Replace(msg, unit, "X", 1), strings.Replace(msg, "245760", "0", 1)} {
			if _, err = drawMarks(bad, cpu, true); err == nil {
				t.Fatal("误认了协同结果", bad)
			}
		}
	}
}

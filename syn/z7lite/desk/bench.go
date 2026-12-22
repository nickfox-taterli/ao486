package main

import (
	"context"
	"errors"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

// 一次启动只收一份成绩. 桌面测试和小引导盘分别对比, 不能拿它们的启动时间混着排.
type score struct {
	ID     int64     `json:"id"`
	CPU    string    `json:"cpu"`
	Vendor string    `json:"vendor"`
	Boot   float64   `json:"boot_ms"`
	Total  float64   `json:"total_ms"`
	Items  []float64 `json:"items_ms"`
	Marks  []string  `json:"marks,omitempty"`
}

func pitValues(raw, vendor string) ([]float64, float64, error) {
	header, data, ok := strings.Cut(raw, "\r\nGO\r\n")
	if !ok || !strings.HasPrefix(header, "CPUID "+vendor+"\r\nAO486 BENCH 1 ") || !strings.Contains(header, "1193182 Hz") {
		return nil, 0, errors.New("引导盘版本或 CPUID 不符")
	}
	lines := strings.Split(data, "\r\n")
	if len(lines) != 10 || lines[5] != "" || lines[7] != "" || lines[8] != "AO486 BENCH PASS" || lines[9] != "" {
		return nil, 0, errors.New("串口结果不完整")
	}
	var values [5][]int
	var sum int64
	for i, line := range lines[:5] {
		if len(line) != 57 || !strings.HasPrefix(line, "RUN "+strconv.Itoa(i+1)+"  ") {
			return nil, 0, errors.New("测试轮数或长度不符")
		}
		for j := range values {
			n, err := strconv.Atoi(strings.TrimSpace(line[7+10*j : 17+10*j]))
			if err != nil || n <= 0 || n > 60*1193182 {
				return nil, 0, errors.New("计时器读数异常")
			}
			values[j] = append(values[j], n)
			sum += int64(n)
		}
	}
	total, err := strconv.ParseInt(strings.TrimSpace(strings.TrimPrefix(lines[6], "TOTAL ")), 10, 64)
	if !strings.HasPrefix(lines[6], "TOTAL ") || err != nil || total < sum || total > 60*1193182 {
		return nil, 0, errors.New("总耗时和各轮结果不符")
	}
	var items []float64
	for _, v := range values {
		sort.Ints(v)
		items = append(items, float64(v[2])*1000/1193182)
	}
	return items, float64(total) * 1000 / 1193182, nil
}

func winRows(raw string) []string {
	var rows []string
	for _, line := range strings.Split(raw, "\n") {
		if strings.HasPrefix(line, "RACE ") {
			rows = append(rows, strings.TrimSpace(line[5:]))
		}
	}
	return rows
}

func winValues(raw, vendor string) ([]float64, error) {
	rows := winRows(raw)
	if len(rows) != 8 || strings.Join(rows[:6], " ") != "START ALU MEMORY DISK RGB END" || rows[7] != "PASS" {
		return nil, errors.New("Win95 的 E9 记录不完整")
	}
	f := strings.Fields(rows[6])
	if len(f) != 13 || f[0] != "DATA" || f[1] != vendor || f[2] != "1111" || f[3] != "4" ||
		strings.Join(f[5:8], " ") != "1024 768 32" || f[12] != "1111" {
		return nil, errors.New("Win95 版本, 处理器, 显示模式或测试结果不符")
	}
	ram, err := strconv.Atoi(f[4])
	if err != nil || ram < 129000 || ram >= 131072 {
		return nil, errors.New("Win95 内存配置不符")
	}
	var items []float64
	for _, field := range f[8:12] {
		v, err := strconv.Atoi(field)
		if err != nil || v < 0 || v > 120000 {
			return nil, errors.New("Win95 计时异常")
		}
		items = append(items, float64(v))
	}
	return items, nil
}

func (m *manager) record(g *guest, result score, err error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.current != g {
		return
	}
	if err != nil {
		m.benchError = err.Error()
		return
	}
	if m.scores == nil {
		m.scores = make(map[string]score)
	}
	m.scores[g.ID] = result
}

func (m *manager) observe(ctx context.Context, g *guest) {
	// 读本次进程的串口或 E9. 只用板上的单调时钟, 避开浏览器轮询和网络延迟.
	path, start, end := "com1", "\r\nGO\r\n", "AO486 BENCH PASS\r\n"
	if g.Mode == "test" || g.drawing() {
		path, start, end = "log", "RACE START\r\n", "RACE PASS\r\n"
		if g.CPU == "tcg" {
			path = "e9"
		}
	}
	var file *os.File
	var raw string
	var first, draw time.Time
	var buf [2048]byte
	delay := 6 * time.Millisecond
	if g.Mode == "test" || g.drawing() {
		delay = 50 * time.Millisecond
	}
	for wait(ctx, delay) {
		if time.Since(g.started) > 480*time.Second {
			m.record(g, score{}, errors.New("等测试结果超时"))
			return
		}
		if file == nil {
			f, err := os.Open(filepath.Join(m.cfg.state, path))
			if err != nil {
				continue
			}
			file = f
			defer file.Close()
		}
		n, err := file.Read(buf[:])
		if (err != nil && err != io.EOF) || len(raw)+n > 128*1024 {
			m.record(g, score{}, errors.New("无法读取本轮测试输出"))
			return
		}
		if n == 0 {
			continue
		}
		now := time.Now()
		raw += string(buf[:n])
		if strings.Contains(raw, "BENCH FAIL") || strings.Contains(raw, "RACE FAIL") {
			m.record(g, score{}, errors.New("客机报告测试失败"))
			return
		}
		if first.IsZero() && strings.Contains(raw, start) {
			first = now
		}
		if g.drawing() && draw.IsZero() && strings.Contains(raw, "RACE DRAW\r\n") {
			draw = now
		}
		if !strings.Contains(raw, end) {
			continue
		}
		if first.IsZero() || !first.After(g.started) || !now.After(first) {
			m.record(g, score{}, errors.New("缺少独立的起止标记"))
			return
		}
		r := score{ID: g.id, CPU: g.CPU, Vendor: "GeniuneAO486", Boot: first.Sub(g.started).Seconds() * 1000, Total: now.Sub(g.started).Seconds() * 1000}
		if g.CPU == "tcg" {
			r.Vendor = "GenuineIntel"
		}
		var failure error
		if g.Mode == "bench" {
			var pit float64
			r.Items, pit, failure = pitValues(raw, r.Vendor)
			if delta := r.Total - r.Boot - pit; failure == nil && (delta < -85 || delta > 85) {
				failure = errors.New("PIT 和 A9 的计时差异超过 85 ms")
			}
		} else if g.drawing() {
			var x, y int
			var rgb string
			r.Items, x, y, rgb, failure = mandelValues(raw, r.Vendor, now.Sub(draw))
			if failure == nil {
				r.Marks, failure = drawMarks(raw, g.CPU, g.Mode == "coop")
			}
			if failure == nil {
				failure = g.verifyMandel(ctx, x, y, rgb)
			}
		} else {
			r.Items, failure = winValues(raw, r.Vendor)
		}
		m.record(g, r, failure)
		return
	}
}

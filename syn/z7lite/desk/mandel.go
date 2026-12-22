package main

import (
	"context"
	"crypto/sha256"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"strconv"
	"strings"
	"time"
)

//go:embed mandel.json
var mandelReference []byte

// 长时间渲染会把 E9 开头挤出日志末尾. 只随分数保存本轮原始进度和设备回执.
func drawMarks(raw, cpu string, coop bool) ([]string, error) {
	want := "COOP A9 384 245760"
	if cpu == "tcg" {
		want = "COOP PL 384 245760"
	}
	var marks []string
	seen := false
	for _, line := range strings.Split(raw, "\n") {
		line = strings.TrimSuffix(line, "\r")
		if strings.HasPrefix(line, "COOP ") {
			if !coop || seen || line != want {
				return nil, errors.New("协同计算来源或完成点数不符")
			}
			seen = true
		} else if !strings.HasPrefix(line, "RACE ") {
			continue
		}
		marks = append(marks, line)
	}
	if coop && !seen {
		return nil, errors.New("没有收到协同计算结果")
	}
	return marks, nil
}

func mandelValues(raw, vendor string, elapsed time.Duration) (items []float64, x, y int, rgb string, err error) {
	var ref struct {
		Steps []int
		RGB   string
	}
	if json.Unmarshal(mandelReference, &ref) != nil || len(ref.Steps) != 24 || len(ref.RGB) != 64 {
		err = errors.New("渲染参考值缺失")
		return
	}
	rows := winRows(raw)
	if len(rows) != 28 || rows[0] != "START" || rows[1] != "DRAW" || rows[27] != "PASS" {
		err = errors.New("渲染进度不完整")
		return
	}
	f := strings.Fields(rows[26])
	if len(f) != 9 || f[0] != "DATA" || f[1] != vendor || f[2] != "1111" || f[3] != "4" || f[5] != "1024" || f[6] != "768" {
		err = errors.New("渲染程序的系统环境不对")
		return
	}
	ram, e1 := strconv.Atoi(f[4])
	x, e2 := strconv.Atoi(f[7])
	y, e3 := strconv.Atoi(f[8])
	if e1 != nil || e2 != nil || e3 != nil || ram < 129000 || ram >= 131072 || x < 0 || x > 384 || y < 0 || y > 384 {
		err = errors.New("渲染窗口位置或内存大小不对")
		return
	}
	last := 0
	for i, n := range ref.Steps {
		prefix := fmt.Sprintf("ROW%d %d ", (i+1)*16, n)
		v, e := strconv.Atoi(strings.TrimPrefix(rows[i+2], prefix))
		if !strings.HasPrefix(rows[i+2], prefix) || e != nil || v < last || v > 480000 {
			err = errors.New("渲染行号, 步数或客机时钟不符")
			return
		}
		last = v
		if (i+1)%6 == 0 {
			items = append(items, float64(v))
		}
	}
	ms := int(elapsed.Milliseconds())
	if delta, limit := ms-last, max(200, ms/10); last <= 0 || ms <= 0 || delta > limit || delta < -limit {
		err = errors.New("渲染的客机时钟与 A9 时钟不符")
		return
	}
	return items, x, y, ref.RGB, nil
}

func (f frame) mandelRGB(x, y int) string {
	if f.w != 1024 || f.h != 768 || x < 0 || x > 384 || y < 0 || y > 384 || len(f.data) != f.w*f.h*4 {
		return ""
	}
	hash := sha256.New()
	var row [640 * 3]byte
	for j := y; j < y+384; j++ {
		p := (j*f.w + x) * 4
		for i := 0; i < len(row); i += 3 {
			row[i], row[i+1], row[i+2] = f.data[p+2], f.data[p+1], f.data[p]
			p += 4
		}
		hash.Write(row[:])
	}
	return fmt.Sprintf("%x", hash.Sum(nil))
}

// E9 比屏幕更新得快. 计时结束后再等最后一条画到屏幕, 没有浏览器连接时也要唤醒取帧.
func (g *guest) verifyMandel(ctx context.Context, x, y int, expected string) error {
	ctx, cancel := context.WithTimeout(ctx, 8*time.Second)
	defer cancel()
	var last uint32
	for ctx.Err() == nil {
		g.video.watch(0, false)
		f, seq := g.video.snapshot()
		if seq != last {
			if f.mandelRGB(x, y) == expected {
				return nil
			}
			last = seq
		}
		if !wait(ctx, 80*time.Millisecond) {
			break
		}
	}
	return errors.New("没有收到正确的 640 x 384 渲染图, 请保持窗口露出")
}

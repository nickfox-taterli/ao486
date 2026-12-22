package main

import (
	"bytes"
	"context"
	"testing"
	"time"
)

func TestVideo(t *testing.T) {
	for _, d := range []int{8, 15, 16, 24, 32} {
		b := []byte("VBE1")
		for _, v := range []int{1, 1, d} {
			b = le.AppendUint32(b, uint32(v))
		}
		switch d {
		case 8:
			b = append(b, make([]byte, 769)...)
			b[16] = 255
		case 15:
			b = append(b, 0, 0x7c)
		case 16:
			b = append(b, 0, 0xf8)
		case 24:
			b = append(b, 0, 0, 255)
		case 32:
			b = append(b, 0, 0, 255, 3)
		}
		f, err := display(b)
		if err != nil || !bytes.Equal(f.rgba().Pix, []byte{255, 0, 0, 255}) {
			t.Fatal(d, err)
		}
		if _, err := display(b[:len(b)-1]); err == nil {
			t.Fatal("漏查短帧")
		}
	}
	b := make([]byte, 263001)
	r := b[262144:]
	r[1] = 1
	r[8+19] = 1
	r[8+10] = 32
	r[56+3] = 3
	r[88+9] = 63
	r[856] = 255
	b[65536] = 3
	b[131072] = 128
	f, err := display(b)
	if err != nil || f.w != 8 || f.h != 1 || f.data[2] != 255 || f.data[6] != 0 {
		t.Fatal("文字显存", err)
	}
	r[40+6], r[56+18] = 1, 15
	b[0], b[65536], b[131072] = 64, 64, 0
	f, err = display(b)
	if err != nil || f.data[2] != 0 || f.data[6] != 255 {
		t.Fatal("平面显存", err)
	}
	r[40+5] = 64
	b[0] = 3
	f, err = display(b)
	if err != nil || f.w != 4 || f.data[2] != 255 {
		t.Fatal("256 色", err)
	}
}

func TestTwoViews(t *testing.T) {
	s := screen{}
	a := frame{100, 81, make([]byte, 100*81*4)}
	s.publish(a)
	old := s.packet(0)
	if len(old) != 16+len(a.data) {
		t.Fatal("首帧长度")
	}
	seq := le.Uint32(old)
	s.publish(a)
	if s.packet(seq) != nil {
		t.Fatal("静帧重复传输")
	}
	b := frame{100, 81, bytes.Clone(a.data)}
	b.data[(80*100+99)*4] = 1
	s.publish(b)
	end := s.packet(seq)
	if len(end) != 16+4*17*4 || le.Uint16(end[8:]) != 96 || le.Uint16(end[10:]) != 64 {
		t.Fatal("右下角的半块", len(end))
	}
	c := frame{100, 81, bytes.Clone(b.data)}
	c.data[0] = 2
	c.data[32*4] = 3
	s.publish(c)
	if len(s.packet(le.Uint32(end))) != 16+64*32*4 {
		t.Fatal("合并水平相邻块")
	}
	if len(s.packet(seq)) != len(end)+8+64*32*4 {
		t.Fatal("慢的浏览器漏了改动")
	}
	s.clear()
	if len(s.packet(seq)) != 0 {
		t.Fatal("关机后残留画面")
	}
	s.publish(c)
	if len(s.packet(seq)) != len(old) {
		t.Fatal("重启没有补发首帧")
	}
}

func TestLatest(t *testing.T) {
	var s screen
	s.publish(frame{1, 1, []byte{1, 2, 3, 4}})
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	go func() {
		for !s.active() && wait(ctx, time.Millisecond) {
		}
		s.publish(frame{1, 1, []byte{2, 0, 0, 0}})
	}()
	if f := s.latest(ctx); f.data[0] != 2 {
		t.Fatal("拿到了休眠前的画面")
	}
}

func TestFrameNotify(t *testing.T) {
	var s screen
	check := func(ch <-chan struct{}, ready bool) {
		t.Helper()
		select {
		case <-ch:
			if !ready {
				t.Fatal("没有改动就发了通知")
			}
		default:
			if ready {
				t.Fatal("更新了画面却没通知")
			}
		}
	}
	first := s.watch(0, true)
	if first == nil || s.watch(0, false) != nil {
		t.Fatal("首帧订阅状态不对")
	}
	f := frame{1, 1, []byte{1, 2, 3, 0}}
	s.publish(f)
	check(first, true)
	_, seq := s.snapshot()
	a, b := s.watch(seq, true), s.watch(seq, true)
	if a == nil || b == nil || s.watch(0, true) != nil {
		t.Fatal("只让已经收到最新帧的浏览器等")
	}
	s.publish(f)
	check(a, false)
	s.publish(frame{1, 1, []byte{0, 2, 3, 0}})
	check(a, true)
	check(b, true)
	if s.watch(seq, true) != nil {
		t.Fatal("已经有更新却还在等")
	}
	_, seq = s.snapshot()
	last := s.watch(seq, true)
	s.clear()
	check(last, true)
}

func TestInputBurst(t *testing.T) {
	var s screen
	const base = 16 * time.Millisecond
	if s.interval(base) != base {
		t.Fatal("没输入时提前取了帧")
	}
	s.afterInput([]event{{Kind: "down", Code: "MetaLeft"}, {Kind: "mouse", Buttons: 1}})
	if s.interval(base) != base {
		t.Fatal("普通按键不该抢着取帧")
	}
	s.afterInput([]event{{Kind: "up", Code: "MetaLeft"}, {Kind: "mouse", Y: -1}})
	if s.interval(base) != 4*time.Millisecond || s.active() {
		t.Fatal("短时加速只该改采样间隔")
	}
	s.quickUntil = time.Now().Add(-time.Second)
	if s.interval(base) != base {
		t.Fatal("输入结束后没恢复原来的间隔")
	}
}

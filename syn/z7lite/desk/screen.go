package main

import (
	"bytes"
	"context"
	"net/http"
	"sync"
	"time"
)

// 一块里有改动就记下最近一次变动的帧号. 两个浏览器各带自己的帧号, 谁也不会抢掉另一端的更新.
const tile = 32

type screen struct {
	mu sync.Mutex
	frame
	seq, base        uint32
	stamps           []uint32
	watched, sampled time.Time
	changed          chan struct{}
}

// 同一帧上等着的浏览器共用一次通知. 锁内核对帧号, 刚好赶上更新也不会漏掉.
func (s *screen) watch(after uint32, block bool) <-chan struct{} {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.watched = time.Now()
	if !block || (s.data != nil && after != s.seq) {
		return nil
	}
	if s.changed == nil {
		s.changed = make(chan struct{})
	}
	return s.changed
}
func (s *screen) active() bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	return time.Since(s.watched) < 3*time.Second
}

func (s *screen) next() uint32 {
	if s.changed != nil {
		close(s.changed)
		s.changed = nil
	}
	s.seq++
	if s.seq == 0 {
		s.seq = 1
		s.base = 1
	}
	return s.seq
}
func (s *screen) clear() {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.frame = frame{}
	s.stamps = nil
	s.base = s.next()
}

// 把新的一帧交给这里后, 采集端不再改写这段内存.
func (s *screen) publish(f frame) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.sampled = time.Now()
	if s.w != f.w || s.h != f.h || s.seq == ^uint32(0) {
		s.base = s.next()
		s.frame = f
		s.stamps = make([]uint32, ((s.w+tile-1)/tile)*((s.h+tile-1)/tile))
		return
	}
	// RFB 有时回零块, 这时底下还是原来那块内存.
	if len(f.data) != 0 && &s.data[0] == &f.data[0] {
		return
	}
	var mark uint32
	k := 0
	for y := 0; y < s.h; y += tile {
		for x := 0; x < s.w; x += tile {
			n := min(tile, s.w-x) * 4
			for j := y; j < min(s.h, y+tile); j++ {
				p := (j*s.w + x) * 4
				if !bytes.Equal(s.data[p:p+n], f.data[p:p+n]) {
					if mark == 0 {
						mark = s.next()
					}
					s.stamps[k] = mark
					break
				}
			}
			k++
		}
	}
	if mark != 0 {
		s.frame = f
	}
}

// 直接打开截图链接也能唤醒采集. 不把上次看过的旧画面立即交出去.
func (s *screen) latest(ctx context.Context) frame {
	s.mu.Lock()
	start := time.Now()
	idle := start.Sub(s.watched) >= 3*time.Second
	s.watched = start
	s.mu.Unlock()
	for {
		s.mu.Lock()
		f, sample := s.frame, s.sampled
		s.watched = time.Now()
		s.mu.Unlock()
		if f.w != 0 && (!idle || !sample.Before(start) || time.Since(start) > time.Second) {
			return f
		}
		if time.Since(start) > 4*time.Second || !wait(ctx, 25*time.Millisecond) {
			return f
		}
	}
}

func (s *screen) snapshot() (frame, uint32) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.frame, s.seq
}

func rect(out []byte, f frame, x, y, w, h int) []byte {
	for _, v := range []int{x, y, w, h} {
		out = le.AppendUint16(out, uint16(v))
	}
	for i := y; i < y+h; i++ {
		p := (i*f.w + x) * 4
		out = append(out, f.data[p:p+w*4]...)
	}
	return out
}

// 包头是帧号, 宽, 高. 后面依次跟矩形坐标和 BGRX, 同一行相邻的脏块合在一起传.
func (s *screen) packet(after uint32) []byte {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.data == nil || after == s.seq {
		return nil
	}
	all := after == 0 || after < s.base || after > s.seq
	n := 0
	if !all {
		for _, v := range s.stamps {
			if v > after {
				n++
			}
		}
		all = n*4 >= len(s.stamps)*3
	}
	size := 8 + n*(8+tile*tile*4)
	if all {
		size = 16 + len(s.data)
	}
	buf := make([]byte, 0, size)
	buf = le.AppendUint32(buf, s.seq)
	buf = le.AppendUint16(buf, uint16(s.w))
	buf = le.AppendUint16(buf, uint16(s.h))
	if all {
		return rect(buf, s.frame, 0, 0, s.w, s.h)
	}
	k := 0
	for y := 0; y < s.h; y += tile {
		x := 0
		for x < s.w {
			if s.stamps[k] <= after {
				k++
				x += tile
				continue
			}
			first := x
			for x < s.w && s.stamps[k] > after {
				x += tile
				k++
			}
			buf = rect(buf, s.frame, first, y, min(x, s.w)-first, min(tile, s.h-y))
		}
	}
	return buf
}

func noPicture(w http.ResponseWriter) {
	http.Error(w, "还在等第一帧", http.StatusServiceUnavailable)
}

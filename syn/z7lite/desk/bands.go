package main

import (
	"io"
	"os"
	"syscall"
)

// 一台客机只用一个读取器. 更新不连续或尺寸变化时先补整屏, 不能拿旧画面猜中间漏了哪些行.
type bandReader struct {
	seq     uint64
	w, h    int
	scratch []byte
}

func (b *bandReader) read(path string, s *screen) error {
	f, err := os.Open(path)
	if err != nil {
		return err
	}
	defer f.Close()
	if err = syscall.Flock(int(f.Fd()), syscall.LOCK_SH); err != nil {
		return err
	}
	info, err := f.Stat()
	if err != nil {
		return err
	}
	var header [32]byte
	n, err := f.ReadAt(header[:], 0)
	if err != nil && err != io.EOF {
		return err
	}
	if n < 16 {
		return badFrame
	}
	if info.Size() != 263001 && string(header[:4]) == "VBR1" {
		if n != len(header) {
			return badFrame
		}
		return b.update(f, info.Size(), header[:], s)
	}
	b.seq = 0
	if info.Size() > 1600*1200*4+784 {
		return badFrame
	}
	data := make([]byte, int(info.Size()))
	if _, err = f.ReadAt(data, 0); err != nil {
		return err
	}
	img, err := display(data)
	if err != nil {
		return err
	}
	s.publish(img)
	return nil
}

func (b *bandReader) update(r io.ReaderAt, size int64, head []byte, s *screen) error {
	w, h := int(le.Uint32(head[4:])), int(le.Uint32(head[8:]))
	seq := le.Uint64(head[16:])
	top, n := int(le.Uint32(head[24:])), int(le.Uint32(head[28:]))
	if w < 1 || w > 1600 || h < 1 || h > 1200 || le.Uint32(head[12:]) != 32 || size != 32+int64(w*h*4) ||
		seq == 0 || top < 0 || top >= h || n < 1 || n > h-top {
		return badFrame
	}
	if b.seq == 0 || seq != b.seq+1 || w != b.w || h != b.h {
		top, n = 0, h
	}
	full := n == h
	length := w * n * 4
	// 小段数据在下次采集时复用. 整屏则直接交给画面管理, 以后不再写这块内存.
	var data []byte
	if full {
		data = make([]byte, length)
	} else {
		if cap(b.scratch) < length {
			b.scratch = make([]byte, length)
		}
		data = b.scratch[:length]
	}
	if _, err := r.ReadAt(data, int64(32+top*w*4)); err != nil {
		return err
	}
	if full {
		s.publish(frame{w, h, data})
	} else if err := s.patchRows(w, h, top, top+n, data); err != nil {
		b.seq = 0
		return err
	}
	b.w, b.h, b.seq = w, h, seq
	return nil
}

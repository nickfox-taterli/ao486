package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net"
	"time"
)

var be = binary.BigEndian

func size(w, h int) (frame, error) {
	if w < 1 || h < 1 || w > 2048 || h > 1536 {
		return frame{}, badFrame
	}
	return frame{w, h, make([]byte, w*h*4)}, nil
}

func skip(r io.Reader, n uint32) error {
	if n > 1<<20 {
		return badFrame
	}
	_, err := io.CopyN(io.Discard, r, int64(n))
	return err
}

// QEMU 只在板上的 Unix 套接字开 VNC. 这里约定 32 位真彩色, 原始矩形和动态分辨率.
func handshake(r io.Reader, w io.Writer) (frame, error) {
	var b [256]byte
	if _, err := io.ReadFull(r, b[:12]); err != nil {
		return frame{}, err
	}
	if string(b[:12]) != "RFB 003.008\n" {
		return frame{}, errors.New("需要 RFB 3.8")
	}
	if _, err := w.Write(b[:12]); err != nil {
		return frame{}, err
	}
	if _, err := io.ReadFull(r, b[:1]); err != nil {
		return frame{}, err
	}
	n := int(b[0])
	if _, err := io.ReadFull(r, b[:n]); err != nil {
		return frame{}, err
	}
	if !bytes.Contains(b[:n], []byte{1}) {
		return frame{}, errors.New("板上的 VNC 握手失败")
	}
	if _, err := w.Write([]byte{1}); err != nil {
		return frame{}, err
	}
	if _, err := io.ReadFull(r, b[:4]); err != nil {
		return frame{}, err
	}
	if be.Uint32(b[:4]) != 0 {
		return frame{}, errors.New("板上的 VNC 拒绝连接")
	}
	if _, err := w.Write([]byte{1}); err != nil {
		return frame{}, err
	}
	if _, err := io.ReadFull(r, b[:24]); err != nil {
		return frame{}, err
	}
	if err := skip(r, be.Uint32(b[20:])); err != nil {
		return frame{}, err
	}
	if _, err := w.Write([]byte{
		0, 0, 0, 0, 32, 24, 0, 1, 0, 255, 0, 255, 0, 255, 16, 8, 0, 0, 0, 0,
		2, 0, 0, 2, 0, 0, 0, 0, 255, 255, 255, 33,
	}); err != nil {
		return frame{}, err
	}
	return size(int(be.Uint16(b[:2])), int(be.Uint16(b[2:4])))
}

func update(r io.Reader, prev frame) (out frame, resize bool, err error) {
	var h [12]byte
	for {
		if _, err = io.ReadFull(r, h[:1]); err != nil {
			return
		}
		if h[0] == 0 {
			break
		}
		switch h[0] {
		case 2:
			continue
		case 3:
			if _, err = io.ReadFull(r, h[:7]); err != nil {
				return
			}
			if err = skip(r, be.Uint32(h[3:7])); err != nil {
				return
			}
		default:
			err = fmt.Errorf("不认识 RFB 消息 %d", h[0])
			return
		}
	}
	if _, err = io.ReadFull(r, h[:3]); err != nil {
		return
	}
	n := be.Uint16(h[1:3])
	out = prev
	if n == 0 {
		return
	}
	out.data = bytes.Clone(prev.data)
	for i := 0; i < int(n); i++ {
		if _, err = io.ReadFull(r, h[:]); err != nil {
			return
		}
		x, y := int(be.Uint16(h[:])), int(be.Uint16(h[2:]))
		w, l := int(be.Uint16(h[4:])), int(be.Uint16(h[6:]))
		switch mode := int32(be.Uint32(h[8:])); mode {
		case -223:
			out, err = size(w, l)
			resize = true
			return
		case 0:
			if x+w > out.w || y+l > out.h {
				err = badFrame
				return
			}
			for j := y; j < y+l; j++ {
				pos := (j*out.w + x) * 4
				if _, err = io.ReadFull(r, out.data[pos:pos+w*4]); err != nil {
					return
				}
			}
		default:
			err = fmt.Errorf("不认识 RFB 编码 %d", mode)
			return
		}
	}
	return
}

func wait(ctx context.Context, t time.Duration) bool {
	select {
	case <-ctx.Done():
		return false
	case <-time.After(t):
		return true
	}
}

func (s *screen) rfb(ctx context.Context, path string) error {
	link, err := net.DialTimeout("unix", path, time.Second)
	if err != nil {
		return err
	}
	defer link.Close()
	closeOnStop := context.AfterFunc(ctx, func() { link.Close() })
	defer closeOnStop()
	r := bufio.NewReaderSize(link, 32768)
	link.SetDeadline(time.Now().Add(5 * time.Second))
	f, err := handshake(r, link)
	if err != nil {
		return err
	}
	link.SetDeadline(time.Time{})
	var delta byte
	for ctx.Err() == nil {
		// 没有浏览器看时停掉拉帧, 让 A9 留给客机.
		for !s.active() {
			if !wait(ctx, 150*time.Millisecond) {
				return nil
			}
		}
		cmd := []byte{3, delta, 0, 0, 0, 0, 0, 0, 0, 0}
		be.PutUint16(cmd[6:], uint16(f.w))
		be.PutUint16(cmd[8:], uint16(f.h))
		if _, err = link.Write(cmd); err != nil {
			return err
		}
		var resize bool
		f, resize, err = update(r, f)
		if err != nil {
			return err
		}
		if resize {
			delta = 0
			continue
		}
		s.publish(f)
		delta = 1
		if !wait(ctx, 48*time.Millisecond) {
			return nil
		}
	}
	return nil
}

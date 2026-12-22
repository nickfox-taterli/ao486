package main

import (
	"encoding/binary"
	"errors"
	"image"
)

// PL 的 VBE 快照和 QEMU 的 RFB 都能直接交出 BGRX. 让浏览器只转换有变化的块.
type frame struct {
	w, h int
	data []byte
}

func (f frame) rgba() *image.RGBA {
	im := image.NewRGBA(image.Rect(0, 0, f.w, f.h))
	for k := 0; k < len(f.data); k += 4 {
		im.Pix[k] = f.data[k+2]
		im.Pix[k+1] = f.data[k+1]
		im.Pix[k+2] = f.data[k]
		im.Pix[k+3] = 255
	}
	return im
}

var badFrame = errors.New("显存快照尺寸或格式不对")
var le = binary.LittleEndian

func expand5(x uint16) byte { return byte((x & 31) * 255 / 31) }
func expand6(x uint16) byte { return byte((x & 63) * 255 / 63) }

func display(b []byte) (frame, error) {
	if len(b) == 263001 {
		return planar(b)
	}
	if len(b) < 16 || string(b[:4]) != "VBE1" {
		return frame{}, badFrame
	}
	w, h, bpp := int(le.Uint32(b[4:])), int(le.Uint32(b[8:])), int(le.Uint32(b[12:]))
	if w < 1 || h < 1 || w > 1600 || h > 1200 {
		return frame{}, badFrame
	}
	var pal []byte
	b = b[16:]
	switch bpp {
	case 8:
		if len(b) < 768 {
			return frame{}, badFrame
		}
		pal, b = b[:768], b[768:]
	case 15, 16, 24, 32:
	default:
		return frame{}, badFrame
	}
	step := (bpp + 7) / 8
	if len(b) != w*h*step {
		return frame{}, badFrame
	}
	if bpp == 32 {
		return frame{w, h, b}, nil
	}
	out := make([]byte, w*h*4)
	for i, j := 0, 0; i < len(out); i, j = i+4, j+step {
		switch bpp {
		case 8:
			k := int(b[j]) * 3
			out[i], out[i+1], out[i+2] = pal[k+2], pal[k+1], pal[k]
		case 15:
			p := le.Uint16(b[j:])
			out[i], out[i+1], out[i+2] = expand5(p), expand5(p>>5), expand5(p>>10)
		case 16:
			p := le.Uint16(b[j:])
			out[i], out[i+1], out[i+2] = expand5(p), expand6(p>>5), expand5(p>>11)
		case 24:
			copy(out[i:i+3], b[j:j+3])
		}
	}
	return frame{w, h, out}, nil
}

func planar(b []byte) (frame, error) {
	r := b[262144:]
	seq, crt, gfx, at, dac, mask := r[:8], r[8:40], r[40:56], r[56:88], r[88:856], r[856]
	cols := int(crt[1]) + 1
	h := 1 + int(crt[18]) + (int(crt[7]&2) << 7) + (int(crt[7]&64) << 3)
	stride := int(crt[19]) * 2
	cell := int(crt[9]&31) + 1
	if stride == 0 || cols > 160 || h > 1024 {
		return frame{}, badFrame
	}
	start := int(crt[12])<<8 | int(crt[13])
	cursor := int(crt[14])<<8 | int(crt[15])
	bank := int(seq[3]&3)*16384 + int(seq[3]&16)*512
	text := gfx[6]&1 == 0 && at[16]&1 == 0
	packed := !text && gfx[5]&64 != 0
	cw := 8
	if text {
		if seq[1]&1 == 0 {
			cw = 9
		}
	} else {
		if crt[9]&128 != 0 {
			cell *= 2
		}
		h = max(1, h/cell)
		if packed {
			cw = 4
		}
	}
	var table [256][4]byte
	for i := range table {
		k := byte(i)
		if !packed {
			k = at[i&15] & 63
			if at[16]&128 != 0 {
				k = (k & 15) | (at[20]&3)<<4
			}
			k |= (at[20] & 12) << 4
		}
		pos := int(k&mask) * 3
		for j := 0; j < 3; j++ {
			table[i][2-j] = byte((int(dac[pos+j]&63)*255 + 31) / 63)
		}
	}
	w := cols * cw
	f := frame{w, h, make([]byte, w*h*4)}
	dst := 0
	for y := 0; y < h; y++ {
		line := y
		if text {
			line = y / cell
		}
		for x := 0; x < cols; x++ {
			pos := (start + line*stride + x) & 65535
			if packed {
				for p := 0; p < 4; p++ {
					copy(f.data[dst:dst+4], table[b[p*65536+pos]][:])
					dst += 4
				}
				continue
			}
			// 每个字格有 8 或 9 个点. 画表格时才把第 8 点复制到第 9 点.
			ch, style := b[pos], b[pos+65536]
			dots := b[131072+bank+int(ch)*32+y%cell]
			if text && crt[10]&32 == 0 && pos == cursor && y%cell >= int(crt[10]&31) && y%cell <= int(crt[11]&31) {
				dots = 255
			}
			for i := 0; i < cw; i++ {
				var idx byte
				if text {
					bit := i
					if i == 8 && ch >= 192 && ch < 224 && at[16]&4 != 0 {
						bit = 7
					}
					idx = style >> 4
					if at[16]&8 != 0 {
						idx &= 7
					}
					if dots&(128>>bit) != 0 {
						idx = style & 15
					}
				} else {
					for p := 0; p < 4; p++ {
						idx |= ((b[p*65536+pos] >> (7 - i)) & 1) << p
					}
					idx &= at[18]
				}
				copy(f.data[dst:dst+4], table[idx][:])
				dst += 4
			}
		}
	}
	return f, nil
}

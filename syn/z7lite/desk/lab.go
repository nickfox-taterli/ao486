package main

import (
	"encoding/binary"
	"errors"
	"fmt"
	"hash/fnv"
	"net/http"
	"os"
	"strings"
)

const labOffset = 64 * 512

type labState struct {
	Ready   bool   `json:"ready"`
	Busy    bool   `json:"busy"`
	Seq     uint32 `json:"seq"`
	Hash    string `json:"hash"`
	Bytes   int    `json:"bytes"`
	Build   int    `json:"build"`
	Exit    int    `json:"exit"`
	BuildMS uint32 `json:"build_ms"`
	RunMS   uint32 `json:"run_ms"`
	Size    uint32 `json:"size"`
	Output  string `json:"output"`
	Error   string `json:"error"`
}

func newLabDisk(dir string) error {
	f, err := os.OpenFile(dir+"/lab.img", os.O_CREATE|os.O_EXCL|os.O_RDWR, 0600)
	if err != nil {
		return err
	}
	defer f.Close()
	return f.Truncate(2 << 20)
}

func (s *labState) publish(dir, code string) error {
	if !s.Ready || s.Busy || s.Error != "" {
		return errors.New("请先等客机编译器就绪")
	}
	if len(code) > 8192 || strings.TrimSpace(code) == "" || strings.ContainsRune(code, 0) {
		return errors.New("源码需要 1 到 8192 个字节, 不能有空字符")
	}
	f, err := os.OpenFile(dir+"/lab.img", os.O_WRONLY, 0)
	if err != nil {
		return err
	}
	defer f.Close()
	// 正文先写, 头部最后发布. 即使刚巧碰上一次客机读盘, 序号和 FNV 都得对上才会编译.
	if _, err = f.WriteAt([]byte(code), labOffset+512); err != nil {
		return err
	}
	sum := fnv.New32a()
	sum.Write([]byte(code))
	id := s.Seq + 1
	if id == 0 {
		id = 1
	}
	var hdr [512]byte
	for i, v := range []uint32{0x4343375a, id, uint32(len(code)), sum.Sum32()} {
		binary.LittleEndian.PutUint32(hdr[4*i:], v)
	}
	if _, err = f.WriteAt(hdr[:], labOffset); err != nil {
		return err
	}
	*s = labState{Seq: id, Hash: fmt.Sprintf("%08x", sum.Sum32()), Bytes: len(code), Ready: true, Busy: true}
	return nil
}

func (s *labState) refresh(dir string) {
	if s.Error != "" || s.Ready && !s.Busy {
		return
	}
	s.receive(tail(dir+"/com1", 32768))
}

func (s *labState) receive(log string) {
	var out strings.Builder
	active := false
	start := fmt.Sprintf("LAB START %d %s %d", s.Seq, s.Hash, s.Bytes)
	for {
		line, left, ok := strings.Cut(log, "\n")
		if !ok {
			return
		}
		log = left
		line = strings.TrimSuffix(line, "\r")
		if line == "LAB READY" {
			s.Ready = true
		} else if strings.HasPrefix(line, "LAB ERROR ") {
			s.Error = line
			s.Busy = false
			return
		} else if !s.Busy {
			continue
		} else if line == start {
			active = true
			out.Reset()
		} else if !active {
			continue
		} else if text, ok := strings.CutPrefix(line, "| "); ok {
			out.WriteString(text)
			out.WriteByte('\n')
		} else if strings.HasPrefix(line, "LAB DONE ") && len(strings.Fields(line)) == 9 {
			var id, buildMS, runMS, size uint32
			var hash string
			var build, exit int
			n, err := fmt.Sscanf(line, "LAB DONE %d %s %d %d %d %d %d", &id, &hash, &build, &exit, &buildMS, &runMS, &size)
			if n != 7 || err != nil || id != s.Seq || hash != s.Hash {
				continue
			}
			s.Build, s.Exit, s.BuildMS, s.RunMS, s.Size = build, exit, buildMS, runMS, size
			s.Output = out.String()
			s.Busy = false
			return
		}
	}
}

func (m *manager) submit(w http.ResponseWriter, r *http.Request) {
	var data struct {
		ID   int64
		Code string
	}
	if !parse(w, r, &data) {
		return
	}
	// 启动也拿同一把锁, 旧标签页不能给后来的客机写盘.
	m.gate.Lock()
	defer m.gate.Unlock()
	g := m.get()
	if !g.running() || g.id != data.ID || g.Mode != "lab" {
		http.Error(w, "请先启动 Linux C 工作台", 409)
		return
	}
	g.mu.Lock()
	defer g.mu.Unlock()
	g.lab.refresh(m.cfg.state)
	if err := g.lab.publish(m.cfg.state, data.Code); err != nil {
		http.Error(w, err.Error(), 409)
		return
	}
	reply(w, g.lab)
}

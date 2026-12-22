package main

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

const resumeDir = ".ao486-resume"

// 老版 ISA VGA 保存时少了显卡外层结构, 恢复后再取画面会退出. 查实际状态格式, 兼容移植了修正的旧版.
func snapshotCapable(state string) bool {
	if _, err := exec.LookPath("qemu-img"); err != nil {
		return false
	}
	file, err := os.CreateTemp(state, "isa-vga-*.json")
	if err != nil {
		return false
	}
	name := file.Name()
	file.Close()
	defer os.Remove(name)
	ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	if exec.CommandContext(ctx, "qemu-system-i386", "-machine", "isapc", "-display", "none", "-monitor", "none", "-serial", "none", "-net", "none", "-dump-vmstate", name).Run() != nil {
		return false
	}
	b, err := os.ReadFile(name)
	return err == nil && hasISAState(b)
}

func hasISAState(b []byte) bool {
	var vm struct {
		ISA struct {
			Description struct{ Name string }
		} `json:"isa-vga"`
	}
	return json.Unmarshal(b, &vm) == nil && vm.ISA.Description.Name == "vga-isa"
}

// 换过系统盘或换了 QEMU 就重新保存. 不在每次启动时顺序读一遍大盘, 用文件身份和修改时间区分版本.
func savedDisk(raw string) string {
	qemu, err := exec.LookPath("qemu-system-i386")
	if err != nil {
		return ""
	}
	h := sha256.New()
	fmt.Fprint(h, "isapc-486-128-isa-vga-8-ne2k-v1")
	for _, file := range []string{raw, qemu} {
		info, err := os.Stat(file)
		if err != nil || !info.Mode().IsRegular() {
			return ""
		}
		st := info.Sys().(*syscall.Stat_t)
		fmt.Fprintf(h, "|%s|%d|%d|%d|%d", file, st.Dev, st.Ino, info.Size(), info.ModTime().UnixNano())
	}
	return filepath.Join(resumeDir, fmt.Sprintf("%x.qcow2", h.Sum(nil)[:16]))
}

func diskCommand(args ...string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "qemu-img", args...)
	data, err := cmd.CombinedOutput()
	if err != nil {
		return nil, fmt.Errorf("qemu-img %s, %w, %s", args[0], err, data)
	}
	return data, nil
}

func newDisk(raw string) (string, error) {
	if err := os.MkdirAll(resumeDir, 0700); err != nil {
		return "", err
	}
	base, err := filepath.Abs(raw)
	if err != nil {
		return "", err
	}
	tmp, err := os.CreateTemp(resumeDir, "work-*.qcow2")
	if err != nil {
		return "", err
	}
	tmp.Close()
	name := tmp.Name()
	// 只写本次启动的差分盘, 一直保留原始盘给两边做同盘对照.
	if _, err = diskCommand("create", "-q", "-f", "qcow2", "-F", "raw", "-b", base, name); err != nil {
		os.Remove(name)
		return "", err
	}
	return name, nil
}

func checkSaved(path, raw string) error {
	base, err := filepath.Abs(raw)
	if err != nil {
		return err
	}
	data, err := diskCommand("info", "--output=json", path)
	if err != nil {
		return err
	}
	var info struct {
		Format    string
		Base      string `json:"full-backing-filename"`
		Snapshots []struct {
			Name string
			Size int64 `json:"vm-state-size"`
		}
	}
	if json.Unmarshal(data, &info) == nil && info.Format == "qcow2" && info.Base == base {
		for _, s := range info.Snapshots {
			if s.Name == "desktop" && s.Size > 0 {
				return nil
			}
		}
	}
	return errors.New("未在差分盘里找到有效桌面快照")
}

func (g *guest) saveVM() error {
	g.mu.Lock()
	defer g.mu.Unlock()
	if !g.running() || !g.CanSave || g.work == "" || g.target == "" || savedDisk(g.Disk) != g.target {
		return errors.New("请从当前系统盘冷启动 TCG 桌面后再保存")
	}
	if err := g.input.events([]event{{Kind: "reset"}}); err != nil {
		return err
	}
	if g.input.qmp == nil {
		q, err := connect(g.input.path)
		if err != nil {
			return err
		}
		g.input.qmp = q
	}
	q := g.input.qmp
	if err := q.send("stop", nil); err != nil {
		g.input.close()
		return err
	}
	reply, err := q.call("human-monitor-command", message{"command-line": "savevm desktop"}, 110*time.Second)
	if err != nil || reply != "" {
		// 命令行监视器有时把错误作为成功应答中的一行文字返回.
		q.send("cont", nil)
		g.input.close()
		if err != nil {
			return err
		}
		return fmt.Errorf("保存失败, %s", strings.TrimSpace(fmt.Sprint(reply)))
	}
	g.keep = true
	return nil
}

func (m *manager) snapshot(id int64) error {
	m.gate.Lock()
	defer m.gate.Unlock()
	g := m.get()
	if !g.running() || id != g.id {
		return errors.New("客机已经切换或停止")
	}
	if err := g.saveVM(); err != nil {
		return err
	}
	if err := g.stop(); err != nil {
		return err
	}
	// 先等 QEMU 彻底关闭磁盘, 核对可恢复的内存状态, 最后再一次换掉旧版本.
	if err := checkSaved(g.work, g.Disk); err != nil {
		return err
	}
	if savedDisk(g.Disk) != g.target {
		return errors.New("桌面运行期间系统盘或 QEMU 已变更")
	}
	return os.Rename(g.work, g.target)
}

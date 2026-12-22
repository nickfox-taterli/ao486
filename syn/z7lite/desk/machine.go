package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

type profile struct {
	ID      string `json:"id"`
	CPU     string `json:"cpu"`
	Label   string `json:"label"`
	Memory  int    `json:"memory"`
	Mode    string `json:"mode"`
	Disk    string `json:"disk"`
	Web     bool   `json:"web"`
	Missing string `json:"missing,omitempty"`
	CanSave bool   `json:"canSave,omitempty"`
	args    []string
}

type config struct {
	state                                string
	cpu, cache                           int
	windows                              string
	snap, pair, directVideo, ports, rows bool
}

func (p profile) drawing() bool {
	return p.Mode == "mandel" || p.Mode == "coop"
}

func regular(name string) bool {
	info, err := os.Stat(name)
	return err == nil && info.Mode().IsRegular() && info.Size() > 0
}

// 运行项都在这里定义, 网页只传编号. 单独列出缺文件的项, 板上没有 Windows 镜像照样能跑 DOS.
func (cfg config) catalog() []profile {
	var out []profile
	for _, cpu := range []string{"pl", "tcg"} {
		add := func(mode, label, disk string, mb int, web bool) {
			p := profile{ID: cpu + "-" + mode, CPU: cpu, Label: label, Memory: mb, Mode: mode, Disk: disk, Web: web}
			files := []string{disk}
			if mode == "lab" {
				// 每次启动新建一张空盘. PS 只写源码, 计时和输出走客机串口.
				files = nil
				disk = filepath.Join(cfg.state, "lab.img")
			}
			ram := strconv.Itoa(mb)
			windows := mode == "windows" || mode == "test" || p.drawing() || mode == "www" || mode == "resume"
			if cpu == "pl" {
				p.args = []string{"./ao486", "--ram", ram, "--state", cfg.state, "--hdd", disk}
				files = append(files, "ao486", "bochs_legacy")
				if windows {
					files = append(files, "vgabios-vbe.bin")
					p.args = append(p.args, "--vbe", "vgabios-vbe.bin")
					if cfg.directVideo {
						p.args = append(p.args, "--vbe-hp")
					}
				} else {
					files = append(files, "vgabios-lgpl")
				}
				if mode == "dos" {
					files = append(files, "dos.img")
					p.args = append(p.args, "--fd", "dos.img")
				}
				if mode == "linux" || mode == "lab" || mode == "net" {
					file := mode + "-" + ram + ".az7"
					files = append(files, file)
					p.args = append(p.args, "--linux", file)
				}
				if windows || web {
					p.args = append(p.args, "--http", "8086")
				}
			} else {
				if _, err := exec.LookPath("qemu-system-i386"); err != nil {
					p.Missing = "qemu-system-i386"
				}
				accel := fmt.Sprintf("tcg,thread=single,tb-size=%d", cfg.cache)
				p.args = []string{"qemu-system-i386", "-M", "isapc", "-accel", accel, "-cpu", "486,-fpu", "-m", ram,
					"-display", "none", "-vnc", "unix:" + cfg.state + "/display", "-monitor", "none", "-no-reboot",
					"-qmp", "unix:" + cfg.state + "/monitor,server=on,wait=off", "-vga", "none", "-device", "isa-vga,vgamem_mb=8",
					"-serial", "file:" + cfg.state + "/com1", "-debugcon", "file:" + cfg.state + "/e9"}
				drive := "file=" + disk + ",if=ide,format=raw,snapshot=on"
				if cfg.snap && mode == "windows" {
					p.CanSave = true
					drive = ""
				}
				if mode == "resume" {
					path := savedDisk(disk)
					drive = "file=" + path + ",if=ide,format=qcow2"
					if !regular(path) {
						p.Missing = "桌面快照"
					}
					if !cfg.snap {
						p.Missing = "支持 ISA 显卡快照的 QEMU 和 qemu-img"
					}
					p.args = append(p.args, "-loadvm", "desktop")
				}
				if drive != "" {
					p.args = append(p.args, "-drive", drive)
				}
				if windows || web {
					p.args = append(p.args, "-netdev", "user,id=n,restrict=on,hostfwd=tcp:127.0.0.1:8086-10.0.2.15:80",
						"-device", "ne2k_isa,iobase=0x300,irq=10,netdev=n,mac=02:48:60:70:10:01")
				} else {
					p.args = append(p.args, "-net", "none")
				}
				if web {
					p.args = append(p.args, "-device", "z7-io,stats="+cfg.state+"/meters")
				} else if mode == "coop" {
					p.args = append(p.args, "-device", "z7-io,rows=on,stats="+cfg.state+"/meters")
				}
				switch mode {
				case "dos":
					files = append(files, "dos.img")
					p.args = append(p.args, "-boot", "a", "-drive", "file=dos.img,if=floppy,format=raw,snapshot=on")
				case "linux", "lab", "net":
					kernel, initrd := "bzImage", "initramfs.cpio.gz"
					boot := "console=ttyS0,115200 console=tty0 earlyprintk=serial,ttyS0,115200 noapic nolapic"
					if mode == "lab" {
						initrd = "lab.cpio.gz"
					}
					if mode == "net" {
						kernel, initrd = "net/bzImage", "net/initramfs.cpio.gz"
						boot += " ether=10,0x300,eth0"
					}
					files = append(files, kernel, initrd)
					p.args = append(p.args, "-kernel", kernel, "-initrd", initrd, "-append", boot)
				default:
					p.args = append(p.args, "-boot", "c")
				}
			}
			for _, file := range files {
				if !regular(file) {
					p.Missing = file
					break
				}
			}
			out = append(out, p)
		}
		add("windows", "Windows 95", cfg.windows, 128, false)
		if cpu == "tcg" {
			add("resume", "Windows 95 恢复桌面", cfg.windows, 128, false)
		}
		add("test", "Windows 95 性能测试", "race.img", 128, false)
		add("mandel", "Windows 95 分形渲染", "mandel.img", 128, false)
		if cpu == "pl" || cfg.rows {
			add("coop", "Windows 95 协同渲染", "coop.img", 128, false)
		}
		if cpu == "pl" || cfg.ports {
			add("www", "Windows 95 网页服务", "net-vbe.img", 128, true)
			add("net", "Linux 网页服务", "scratch.img", 128, true)
		}
		add("linux", "Linux", "scratch.img", 128, false)
		add("lab", "Linux C 工作台", "lab.img", 128, false)
		add("dos", "FreeDOS", "scratch.img", 32, false)
		add("bench", "486 基准测试", "compare.img", 32, false)
	}
	return out
}

type guest struct {
	id int64
	profile
	started      time.Time
	cmd          *exec.Cmd
	done         chan struct{}
	video        screen
	input        controls
	mu           sync.Mutex
	videoErr     string
	lastErr      string
	work, target string
	keep         bool
	lab          labState
}

func (g *guest) capture(ctx context.Context, dir string) {
	file := filepath.Join(dir, "vga")
	var stamp time.Time
	var reader bandReader
	for ctx.Err() == nil {
		var err error
		if !g.video.active() {
			if !wait(ctx, 70*time.Millisecond) {
				return
			}
			continue
		}
		if g.CPU == "tcg" {
			err = g.video.rfb(ctx, filepath.Join(dir, "display"))
		} else {
			info, stat := os.Stat(file)
			err = stat
			if stat == nil && info.ModTime() == stamp {
				g.video.mu.Lock()
				g.video.sampled = time.Now()
				g.video.mu.Unlock()
			} else if stat == nil {
				if err = reader.read(file, &g.video); err == nil {
					stamp = info.ModTime()
				}
			}
		}
		g.mu.Lock()
		g.videoErr = ""
		if err != nil && !errors.Is(err, os.ErrNotExist) {
			g.videoErr = err.Error()
		}
		g.mu.Unlock()
		// 没有更新只看时间戳. 真彩色窗口有改动时由读取器补齐相应的行.
		if !wait(ctx, g.video.interval(16*time.Millisecond)) {
			return
		}
	}
}
func (g *guest) running() bool {
	if g == nil {
		return false
	}
	select {
	case <-g.done:
		return false
	default:
		return true
	}
}

type manager struct {
	cfg        config
	gate       sync.Mutex
	mu         sync.RWMutex
	current    *guest
	relays     atomic.Uint64
	scores     map[string]score
	benchError string
}

func (m *manager) get() *guest {
	m.mu.RLock()
	defer m.mu.RUnlock()
	return m.current
}

func (g *guest) stop() error {
	if !g.running() {
		return nil
	}
	if err := g.cmd.Process.Signal(syscall.SIGTERM); err != nil && !errors.Is(err, os.ErrProcessDone) {
		return err
	}
	select {
	case <-g.done:
		return nil
	case <-time.After(6 * time.Second):
		return errors.New("客机结束超时")
	}
}

func (m *manager) change(id string, expected int64) error {
	m.gate.Lock()
	defer m.gate.Unlock()
	old := m.get()
	if expected >= 0 && (old == nil && expected != 0 || old != nil && old.id != expected) {
		return errors.New("客机已经切换, 请刷新")
	}
	if id == "stop" {
		return old.stop()
	}
	var p profile
	for _, entry := range m.cfg.catalog() {
		if entry.ID == id {
			p = entry
			break
		}
	}
	if p.ID == "" {
		return errors.New("运行项不存在")
	}
	if p.Missing != "" {
		return fmt.Errorf("缺少 %s", p.Missing)
	}
	if p.CPU == "pl" {
		if exec.Command("sha256sum", "-c", "--status", filepath.Join(m.cfg.state, "loaded")).Run() != nil {
			return errors.New("板上位流还没加载或已经换过, 请先用 run.py deploy --hp")
		}
		if err := exec.Command("./probe", "--info").Run(); err != nil {
			return errors.New("读不到 PL, 先装入 7010 位流")
		}
	}
	if p.Mode == "resume" && (!old.running() || old.Mode != "resume") {
		if err := checkSaved(savedDisk(p.Disk), p.Disk); err != nil {
			return err
		}
	}
	if err := old.stop(); err != nil {
		return err
	}
	dir := m.cfg.state
	// 和命令行工具共用会话锁. 另外启动的 PL 客机还在跑时, 不动它的状态文件.
	lock, err := os.OpenFile(dir+"/lock", os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return err
	}
	var retained bool
	defer func() {
		if !retained {
			lock.Close()
		}
	}()
	if err = syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		return errors.New("板上另有客机在运行")
	}
	for _, name := range []string{"display", "monitor", "status", "vga", "text", "e9", "com1", "input", "meters", "lab.img"} {
		if err = os.Remove(filepath.Join(dir, name)); err != nil && !os.IsNotExist(err) {
			return err
		}
	}
	if p.Mode == "lab" {
		if err = newLabDisk(dir); err != nil {
			return err
		}
	}
	args := p.args
	var work, target string
	if p.CanSave {
		target = savedDisk(p.Disk)
		work, err = newDisk(p.Disk)
		if err != nil {
			return err
		}
		defer func() {
			if !retained {
				os.Remove(work)
			}
		}()
		args = append(args, "-drive", "file="+work+",if=ide,format=qcow2")
	}
	if m.cfg.cpu >= 0 {
		args = append([]string{"taskset", "-c", strconv.Itoa(m.cfg.cpu)}, args...)
	}
	cmd := exec.Command(args[0], args[1:]...)
	cmd.SysProcAttr = &syscall.SysProcAttr{Pdeathsig: syscall.SIGTERM}
	stderr, err := os.Create(dir + "/log")
	if err != nil {
		return err
	}
	defer stderr.Close()
	cmd.Stderr = stderr
	controller := controls{path: dir + "/input"}
	if p.CPU == "pl" {
		cmd.Env = append(os.Environ(), "Z7_VBE_ROWS=1")
		serial, err := os.Create(dir + "/com1")
		if err != nil {
			return err
		}
		defer serial.Close()
		cmd.Stdout = serial
		// C++ 进程自己持锁到退出. QEMU 可能自行关闭继承来的描述符, 这边也留一份.
		if err = syscall.Flock(int(lock.Fd()), syscall.LOCK_UN); err != nil {
			return err
		}
	} else {
		cmd.ExtraFiles = []*os.File{lock}
		cmd.Stdout = stderr
		controller = controls{tcg: true, path: dir + "/monitor"}
	}
	g := &guest{id: time.Now().UnixMicro(), profile: p, work: work, target: target, started: time.Now(), cmd: cmd, input: controller, done: make(chan struct{})}
	if err = cmd.Start(); err != nil {
		return err
	}
	retained = p.CPU == "tcg"
	log.Printf("启动 %s, PID %d", p.ID, cmd.Process.Pid)
	m.mu.Lock()
	m.current = g
	m.benchError = ""
	delete(m.scores, p.ID)
	m.mu.Unlock()
	ctx, cancel := context.WithCancel(context.Background())
	if g.Mode == "bench" || g.Mode == "test" || g.drawing() {
		go m.observe(ctx, g)
	}
	go func() {
		err := cmd.Wait()
		cancel()
		g.mu.Lock()
		g.input.close()
		if g.work != "" && !g.keep {
			os.Remove(g.work)
		}
		if retained {
			lock.Close()
		}
		if err != nil {
			g.lastErr = err.Error()
		}
		g.mu.Unlock()
		close(g.done)
		log.Printf("结束 %s, PID %d", p.ID, cmd.Process.Pid)
	}()
	// QEMU 加载显卡状态时还没准备好处理 VNC. 等主循环能应答并且 CPU 真在跑, 再开放采集.
	if p.CPU == "tcg" {
		if err := g.awaitQEMU(); err != nil {
			g.stop()
			return err
		}
	}
	go g.capture(ctx, dir)
	return nil
}

func (g *guest) awaitQEMU() error {
	until := time.Now().Add(24 * time.Second)
	for g.running() && time.Now().Before(until) {
		g.mu.Lock()
		if g.input.qmp == nil {
			g.input.qmp, _ = connect(g.input.path)
		}
		ready := false
		if q := g.input.qmp; q != nil {
			r, err := q.call("query-status", nil, 3*time.Second)
			if err != nil {
				g.input.close()
			} else if status, ok := r.(message); ok {
				ready = status["running"] == true
			}
		}
		g.mu.Unlock()
		if ready {
			return nil
		}
		time.Sleep(60 * time.Millisecond)
	}
	return errors.New("QEMU 没有进入运行状态, 请检查调试输出")
}

func tail(path string, n int64) string {
	f, err := os.Open(path)
	if err != nil {
		return ""
	}
	defer f.Close()
	if info, err := f.Stat(); err == nil && info.Size() > n {
		f.Seek(-n, io.SeekEnd)
	}
	b, _ := io.ReadAll(io.LimitReader(f, n))
	return strings.ToValidUTF8(string(b), "")
}

func (m *manager) status() message {
	g := m.get()
	res := message{"run": false, "id": int64(0), "pair": m.cfg.pair, "relays": m.relays.Load()}
	if g == nil {
		return res
	}
	dir := m.cfg.state
	if g.Mode == "bench" || g.Mode == "test" || g.drawing() {
		m.mu.RLock()
		list := make(map[string]score)
		if m.current == g {
			res["benchError"] = m.benchError
			if g.drawing() {
				// 两次运行都通过了才比较纯绘图用时, 不把开机耗时混进倍数.
				gain := make(map[string]float64)
				for _, cpu := range []string{"pl", "tcg"} {
					plain, mixed := m.scores[cpu+"-mandel"], m.scores[cpu+"-coop"]
					if len(plain.Items) == 4 && len(mixed.Items) == 4 && mixed.Items[3] > 0 {
						gain[cpu] = plain.Items[3] / mixed.Items[3]
					}
				}
				res["drawGain"] = gain
			}
			for _, cpu := range []string{"pl", "tcg"} {
				if v, ok := m.scores[cpu+"-"+g.Mode]; ok {
					list[cpu] = v
				}
			}
		}
		m.mu.RUnlock()
		res["scores"] = list
	}
	res["profile"], res["id"], res["pid"] = g.profile, g.id, g.cmd.Process.Pid
	res["run"], res["uptime"] = g.running(), int(time.Since(g.started).Seconds())
	res["width"], res["height"], res["frame"] = g.video.dimensions()
	res["serial"] = tail(dir+"/com1", 2048)
	res["debug"] = tail(dir+"/log", 1536)
	if g.CPU == "pl" {
		if raw, err := os.ReadFile(dir + "/status"); err == nil && json.Valid(raw) {
			res["pl"] = json.RawMessage(raw)
		}
	} else {
		res["e9"] = tail(dir+"/e9", 1024)
		res["cache"] = m.cfg.cache
		if g.Web {
			res["bridge"] = ioStatus(dir, g)
		}
	}
	g.mu.Lock()
	if g.Mode == "lab" {
		g.lab.refresh(dir)
		res["lab"] = g.lab
	}
	res["videoError"], res["error"] = g.videoErr, g.lastErr
	g.mu.Unlock()
	return res
}

package main

import (
	"context"
	"embed"
	"encoding/json"
	"flag"
	"fmt"
	"image/png"
	"io"
	"log"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"path/filepath"
	"regexp"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

//go:embed index.html desk.css desk.js examples/queens.c
var assets embed.FS

func reply(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(v)
}
func parse(w http.ResponseWriter, r *http.Request, v any) bool {
	limit := int64(16384)
	if r.URL.Path == "/api/source" {
		// JSON 可以把一个字节展开成六个字符. 真正的源码长度在写入前再检查.
		limit = 8192*6 + 256
	}
	data := json.NewDecoder(http.MaxBytesReader(w, r.Body, limit))
	data.DisallowUnknownFields()
	if data.Decode(v) != nil || data.Decode(new(any)) != io.EOF {
		http.Error(w, "请求内容不对", 400)
		return false
	}
	return true
}

// Linux 已经扣掉了 PL 独占的 DDR 区域. 看 MemAvailable, 也把能回收的文件缓存算上.
func available(data []byte) (uint64, uint64) {
	var total, avail uint64
	var ok bool
	for _, line := range strings.Split(string(data), "\n") {
		f := strings.Fields(line)
		if len(f) != 3 || f[2] != "kB" {
			continue
		}
		n, err := strconv.ParseUint(f[1], 10, 64)
		if err != nil {
			continue
		}
		switch f[0] {
		case "MemTotal:":
			total = n
		case "MemAvailable:":
			avail = n
			ok = true
		}
	}
	if !ok || avail > total {
		return 0, 0
	}
	return avail, total
}

type load struct {
	mu              sync.Mutex
	last            time.Time
	total, idle     [2]uint64
	percent         [2]int
	freeKB, totalKB uint64
}

func (l *load) read() message {
	l.mu.Lock()
	defer l.mu.Unlock()
	if time.Since(l.last) > 500*time.Millisecond {
		b, _ := os.ReadFile("/proc/stat")
		for i, row := range strings.Split(string(b), "\n") {
			if i < 1 || i > 2 {
				continue
			}
			vals := strings.Fields(row)
			if len(vals) < 9 {
				continue
			}
			var sum, quiet uint64
			for j, v := range vals[1:9] {
				ticks, _ := strconv.ParseUint(v, 10, 64)
				sum += ticks
				if j == 3 || j == 4 {
					quiet += ticks
				}
			}
			k := i - 1
			if sum > l.total[k] && quiet >= l.idle[k] && quiet-l.idle[k] <= sum-l.total[k] {
				l.percent[k] = 100 - int(100*(quiet-l.idle[k])/(sum-l.total[k]))
			}
			l.total[k], l.idle[k] = sum, quiet
		}
		memory, _ := os.ReadFile("/proc/meminfo")
		l.freeKB, l.totalKB = available(memory)
		l.last = time.Now()
	}
	// 比较整段操作时用两次原始计数算差值, 免得别的浏览器刷新状态改变了采样间隔.
	return message{"load": l.percent, "arch": runtime.GOARCH, "ticks": l.total, "idle": l.idle,
		"availableKiB": l.freeKB, "totalKiB": l.totalKB}
}

// 客机页和管理台共用板卡网口, 只转发演示程序提供的三个只读入口.
var guestPath = regexp.MustCompile("^/(guest/|(probe|block)/[0-9a-fA-F]{8})$")
var guestClient = http.Client{Transport: &http.Transport{DisableKeepAlives: true}, Timeout: 45 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}

func (m *manager) proxy(w http.ResponseWriter, r *http.Request) {
	g := m.get()
	if !g.running() || !g.Web || !guestPath.MatchString(r.URL.Path) {
		http.NotFound(w, r)
		return
	}
	path := r.URL.Path
	if path == "/guest/" {
		path = "/"
	}
	req, _ := http.NewRequestWithContext(r.Context(), "GET", "http://127.0.0.1:8086"+path, nil)
	req.Close = true
	resp, err := guestClient.Do(req)
	if err != nil {
		http.Error(w, "客机的网页服务还没有就绪", 502)
		return
	}
	defer resp.Body.Close()
	w.Header().Set("Content-Type", resp.Header.Get("Content-Type"))
	w.WriteHeader(resp.StatusCode)
	io.Copy(w, io.LimitReader(resp.Body, 1<<20))
}

// 这份报告来自解压后的双机包. 只开放这一份文件, 不把硬盘目录当网站根目录.
const reportName = "results.html"

func serveReport(w http.ResponseWriter, r *http.Request) {
	if !regular(reportName) {
		http.NotFound(w, r)
		return
	}
	http.ServeFile(w, r, reportName)
}

func (m *manager) routes() http.Handler {
	var stats load
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/profiles", func(w http.ResponseWriter, r *http.Request) { reply(w, m.cfg.catalog()) })
	mux.HandleFunc("GET /api/status", func(w http.ResponseWriter, r *http.Request) {
		status := m.status()
		status["board"] = stats.read()
		status["report"] = regular(reportName)
		reply(w, status)
	})
	mux.HandleFunc("GET /api/frame", func(w http.ResponseWriter, r *http.Request) {
		g := m.get()
		if g == nil {
			w.WriteHeader(204)
			return
		}
		query := r.URL.Query()
		n, _ := strconv.ParseUint(query.Get("after"), 10, 32)
		if query.Get("id") != strconv.FormatInt(g.id, 10) {
			n = 0
		}
		if ready := g.video.watch(uint32(n), query.Get("wait") == "1"); ready != nil {
			timer := time.NewTimer(500 * time.Millisecond)
			defer timer.Stop()
			select {
			case <-r.Context().Done():
				return
			case <-ready:
			case <-timer.C:
			case <-g.done:
			}
		}
		data := g.video.packet(uint32(n))
		if len(data) == 0 {
			w.WriteHeader(204)
			return
		}
		w.Header().Set("X-Session", strconv.FormatInt(g.id, 10))
		w.Header().Set("Content-Type", "application/octet-stream")
		w.Write(data)
	})
	mux.HandleFunc("GET /frame.png", func(w http.ResponseWriter, r *http.Request) {
		g := m.get()
		if g == nil {
			noPicture(w)
			return
		}
		var f frame
		if g.running() {
			f = g.video.latest(r.Context())
		} else {
			f, _ = g.video.snapshot()
		}
		if f.w == 0 {
			noPicture(w)
			return
		}
		w.Header().Set("Content-Type", "image/png")
		enc := png.Encoder{CompressionLevel: png.BestSpeed}
		enc.Encode(w, f.rgba())
	})
	mux.HandleFunc("POST /api/boot", func(w http.ResponseWriter, r *http.Request) {
		var data struct {
			Profile string
			ID      int64
		}
		if !parse(w, r, &data) {
			return
		}
		if err := m.change(data.Profile, data.ID); err != nil {
			http.Error(w, err.Error(), 409)
			return
		}
		reply(w, m.status())
	})
	mux.HandleFunc("POST /api/snapshot", func(w http.ResponseWriter, r *http.Request) {
		var data struct{ ID int64 }
		if !parse(w, r, &data) {
			return
		}
		http.NewResponseController(w).SetWriteDeadline(time.Now().Add(160 * time.Second))
		if err := m.snapshot(data.ID); err != nil {
			http.Error(w, err.Error(), 409)
			return
		}
		reply(w, m.status())
	})
	mux.HandleFunc("POST /api/source", m.submit)
	mux.HandleFunc("POST /api/input", func(w http.ResponseWriter, r *http.Request) {
		var data struct {
			Events []event
			ID     int64
		}
		if !parse(w, r, &data) {
			return
		}
		g := m.get()
		if !g.running() || g.id != data.ID {
			http.Error(w, "客机已经切换或停止", 409)
			return
		}
		g.mu.Lock()
		if g.keep || !g.running() || m.get() != g {
			g.mu.Unlock()
			http.Error(w, "客机已停止", 409)
			return
		}
		err := g.input.events(data.Events)
		g.mu.Unlock()
		if err == nil && len(data.Events) > 0 {
			g.video.afterInput()
		}
		if err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		w.WriteHeader(204)
	})
	for _, p := range []string{"GET /guest/", "GET /probe/", "GET /block/"} {
		mux.HandleFunc(p, m.proxy)
	}
	mux.HandleFunc("GET /pair/", m.pairPage)
	mux.HandleFunc("GET /results.html", serveReport)
	mux.Handle("GET /", http.FileServer(http.FS(assets)))
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("X-Frame-Options", "SAMEORIGIN")
		if r.Method == "POST" {
			if origin := r.Header.Get("Origin"); origin != "" {
				u, err := url.Parse(origin)
				if err != nil || u.Host != r.Host {
					http.Error(w, "请直接打开板上的控制台", 403)
					return
				}
			}
			if strings.Split(r.Header.Get("Content-Type"), ";")[0] != "application/json" {
				http.Error(w, "需要 JSON", 415)
				return
			}
		}
		mux.ServeHTTP(w, r)
	})
}

func main() {
	var cfg config
	var entry, addr string
	flag.StringVar(&cfg.state, "state", "/dev/shm/ao486", "客机运行目录")
	flag.StringVar(&cfg.windows, "disk", "win95.img", "Windows 95 磁盘名")
	flag.IntVar(&cfg.cpu, "cpu", 1, "客机绑定的 A9 核, -1 不绑定")
	flag.IntVar(&cfg.cache, "cache", 128, "TCG 翻译缓存大小, 单位 MiB")
	flag.BoolVar(&cfg.directVideo, "vbe-hp", false, "让 PL 上的 486 通过 HP0 直接访问显存")
	flag.BoolVar(&cfg.pair, "pair", false, "在 eth0 接入 PRX100 双机演示")
	flag.StringVar(&entry, "start", "", "启动项编号")
	flag.StringVar(&addr, "addr", "127.0.0.1:7010", "管理台监听地址")
	flag.Parse()
	if !filepath.IsAbs(cfg.state) || strings.Contains(cfg.state, ",") || !regexp.MustCompile("^[a-zA-Z0-9._-]+$").MatchString(cfg.windows) || cfg.cache < 8 || cfg.cache > 128 {
		log.Fatal("请检查运行目录, 磁盘名和缓存大小")
	}
	if err := os.MkdirAll(cfg.state, 0700); err != nil {
		log.Fatal(err)
	}
	lock, err := os.OpenFile(cfg.state+"/desk.lock", os.O_CREATE|os.O_RDWR, 0600)
	if err != nil || syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB) != nil {
		log.Fatal("同一会话里已有管理台")
	}
	defer lock.Close()
	cfg.snap = snapshotCapable(cfg.state)
	if !cfg.snap {
		log.Print("TCG 桌面快照不可用, 请检查 QEMU 的 ISA VGA 和 qemu-img")
	}
	cfg.ports, cfg.rows = portSupport(cfg.state)
	m := &manager{cfg: cfg}
	if cfg.pair {
		cleanup, err := m.link()
		if err != nil {
			log.Fatal(err)
		}
		defer cleanup()
	}
	srv := http.Server{Addr: addr, Handler: m.routes(), ReadHeaderTimeout: 5 * time.Second, WriteTimeout: 65 * time.Second, IdleTimeout: 20 * time.Second}
	quit, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
	defer stop()
	if entry != "" {
		if err := m.change(entry, 0); err != nil {
			log.Print(err)
		}
	}
	finished := make(chan error, 1)
	go func() { finished <- srv.ListenAndServe() }()
	fmt.Println("Z7-Lite 管理台", addr)
	select {
	case <-quit.Done():
	case err := <-finished:
		log.Print(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	srv.Shutdown(ctx)
	m.change("stop", -1)
}

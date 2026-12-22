package main

import (
	"bytes"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os/exec"
	"regexp"
	"strings"
	"time"
)

const pairLocal = "192.0.2.70"
const pairPeer = "192.0.2.86"

func ip(args ...string) error {
	output, err := exec.Command("ip", append([]string{"-4"}, args...)...).CombinedOutput()
	if err != nil {
		return fmt.Errorf("ip %v, %w, %s", args, err, output)
	}
	return nil
}

// 只添加这一个邻居的端点路由, 保留板上的管理地址和默认网关.
func (m *manager) link() (func(), error) {
	addr := func(op string) error { return ip("address", op, pairLocal, "peer", pairPeer+"/32", "dev", "eth0") }
	if err := addr("add"); err != nil {
		return nil, err
	}
	remove := func() {
		if err := addr("del"); err != nil {
			log.Print(err)
		}
	}
	if err := ip("neigh", "flush", "to", pairPeer+"/32", "dev", "eth0"); err != nil {
		remove()
		return nil, err
	}
	ln, err := net.Listen("tcp4", pairLocal+":8086")
	if err != nil {
		remove()
		return nil, err
	}
	go func() {
		for {
			peer, err := ln.Accept()
			if err != nil {
				return
			}
			g := m.get()
			if peer.RemoteAddr().(*net.TCPAddr).IP.String() != pairPeer || !g.running() || !g.Web {
				peer.Close()
				continue
			}
			go m.relay(peer, g)
		}
	}()
	return func() { ln.Close(); remove() }, nil
}

func (m *manager) relay(peer net.Conn, g *guest) {
	defer peer.Close()
	// PRX100 的 Windows 偶尔要先换页. 收到第一个字节再接本机 486, 别提前耗掉它等请求的时间.
	peer.SetReadDeadline(time.Now().Add(30 * time.Second))
	var first [2048]byte
	n, err := peer.Read(first[:])
	if err != nil || n == 0 || !g.running() || m.get() != g {
		return
	}
	guest, err := net.DialTimeout("tcp4", "127.0.0.1:8086", 3*time.Second)
	if err != nil {
		return
	}
	defer guest.Close()
	if transfer(peer, guest, first[:n]) == nil {
		m.relays.Add(1)
	}
}

func transfer(peer, guest net.Conn, first []byte) error {
	until := time.Now().Add(45 * time.Second)
	peer.SetDeadline(until)
	guest.SetDeadline(until)
	if _, err := guest.Write(first); err != nil {
		return err
	}
	// 一次 HTTP 请求对应一次连接. 向客机送完请求后仍要把最后一段回复读完.
	go func() {
		io.Copy(guest, peer)
		if conn, ok := guest.(*net.TCPConn); ok {
			conn.CloseWrite()
		}
	}()
	n, err := io.Copy(peer, guest)
	if n == 0 && err == nil {
		return io.ErrUnexpectedEOF
	}
	return err
}

var pairPath = regexp.MustCompile("^/pair/((probe|block)/[0-9a-fA-F]{8})?$")

// 网页仍由 PRX100 里的 486 生成. 从管理台打开时, 请求走同一目录, HDMI 预览留给接着采集卡的主机.
func localLinks(page []byte) []byte {
	page = bytes.ReplaceAll(page, []byte("fetch('/'"), []byte("fetch('./'"))
	page = bytes.ReplaceAll(page, []byte("http://127.0.0.1:7010/"), []byte("/"))
	return bytes.ReplaceAll(page, []byte("location.hash!=='#hdmi'"), []byte("true"))
}

func (m *manager) pairPage(w http.ResponseWriter, r *http.Request) {
	g := m.get()
	if !m.cfg.pair || !g.running() || !g.Web || !pairPath.MatchString(r.URL.Path) {
		http.NotFound(w, r)
		return
	}
	path := strings.TrimPrefix(r.URL.Path, "/pair")
	req, _ := http.NewRequestWithContext(r.Context(), "GET", "http://"+pairPeer+path, nil)
	req.Close = true
	resp, err := guestClient.Do(req)
	if err != nil {
		http.Error(w, "还没有连上 PRX100 的网页服务", 502)
		return
	}
	defer resp.Body.Close()
	w.Header().Set("Content-Type", resp.Header.Get("Content-Type"))
	if path == "/" && resp.StatusCode == 200 {
		b, err := io.ReadAll(io.LimitReader(resp.Body, 65537))
		if err != nil || len(b) > 65536 {
			http.Error(w, "PRX100 页面长度不对", 502)
			return
		}
		w.Write(localLinks(b))
		return
	}
	w.WriteHeader(resp.StatusCode)
	io.Copy(w, io.LimitReader(resp.Body, 1<<20))
}

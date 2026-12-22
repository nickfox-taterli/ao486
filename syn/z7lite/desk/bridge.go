package main

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
)

// 先查本次装过的位流和空闲的 GP0, 避免拿旧的计数寄存器当成实验端口.
func portSupport(dir string) (ports, rows bool) {
	if exec.Command("sha256sum", "-c", "--status", filepath.Join(dir, "loaded")).Run() != nil {
		return false, false
	}
	data, err := exec.Command("./probe", "--info").Output()
	var status struct{ Ports, Rows int }
	if err != nil || json.Unmarshal(data, &status) != nil || status.Ports != 1 {
		return false, false
	}
	help, err := exec.Command("qemu-system-i386", "-device", "z7-io,help").CombinedOutput()
	ports = err == nil && bytes.Contains(help, []byte("stats="))
	return ports, ports && status.Rows == 1 && bytes.Contains(help, []byte("rows="))
}

// 文件只在本次会话存在. 网卡收发来自 QEMU, 交换次数和服务就绪位由 A9 从 PL 读回.
func ioStatus(dir string, g *guest) message {
	data, err := os.ReadFile(filepath.Join(dir, "meters"))
	if err != nil || len(data) != 32 {
		return nil
	}
	var word [8]uint32
	for i := range word {
		word[i] = binary.LittleEndian.Uint32(data[i*4:])
	}
	if word[0] != 0x3031375a || int(word[1]) != g.cmd.Process.Pid || word[2] == 0 || word[3] > 1 {
		return nil
	}
	return message{"gp0": true, "pid": word[1], "hz": word[2], "run": g.running(), "ram": g.Memory, "nic": true,
		"http": word[3], "exchanges": word[4], "rx": word[5], "tx": word[6], "full": word[7]}
}

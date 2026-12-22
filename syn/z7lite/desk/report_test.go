package main

import (
	"encoding/json"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
)

func TestReport(t *testing.T) {
	wd, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Chdir(t.TempDir()); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if err := os.Chdir(wd); err != nil {
			t.Fatal(err)
		}
	})
	h := new(manager).routes()
	get := func(path string) *httptest.ResponseRecorder {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest("GET", path, nil))
		return w
	}
	for _, want := range []bool{false, true} {
		const page = "<html><title>486 实测</title></html>"
		if want {
			for _, name := range []string{reportName, "test.img"} {
				if err := os.WriteFile(name, []byte(page), 0600); err != nil {
					t.Fatal(err)
				}
			}
		}
		var status message
		if err := json.Unmarshal(get("/api/status").Body.Bytes(), &status); err != nil || status["report"] != want {
			t.Fatal(status, err)
		}
		w := get("/results.html")
		if !want && w.Code != 404 || want && (w.Code != 200 || w.Body.String() != page ||
			!strings.HasPrefix(w.Header().Get("Content-Type"), "text/html")) {
			t.Fatal(w.Code, w.Body)
		}
		if get("/test.img").Code != 404 || get("/results.html/test.img").Code != 404 {
			t.Fatal("报告路由不该提供硬盘文件")
		}
	}
	// 报告有多张大图, 打开设置只该传回文件开头的对照表.
	body := strings.Repeat("ao486", 4096)
	if err := os.WriteFile(reportName, []byte(body), 0600); err != nil {
		t.Fatal(err)
	}
	w := httptest.NewRecorder()
	r := httptest.NewRequest("GET", "/results.html", nil)
	r.Header.Set("Range", "bytes=0-8191")
	h.ServeHTTP(w, r)
	if w.Code != 206 || w.Body.String() != body[:8192] {
		t.Fatal(w.Code, w.Body.Len())
	}
}

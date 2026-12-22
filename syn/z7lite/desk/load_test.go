package main

import "testing"

func TestAvailable(t *testing.T) {
	data := "MemTotal: 377200 kB\nMemFree: 51024 kB\nMemAvailable: 106202 kB\n"
	if a, total := available([]byte(data)); a != 106202 || total != 377200 {
		t.Fatal(a, total)
	}
	for _, s := range []string{"MemAvailable: 30 kB", "MemTotal: 22 kB", "MemTotal: 4 kB\nMemAvailable: 30 kB", "MemTotal: 40 kB\nMemAvailable: 30 MB"} {
		if _, total := available([]byte(s)); total != 0 {
			t.Fatal(s)
		}
	}
}

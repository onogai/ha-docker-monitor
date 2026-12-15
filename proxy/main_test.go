package main

import (
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type transportFunc func(*http.Request) (*http.Response, error)

func (f transportFunc) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func TestFacade(t *testing.T) {
	for _, tc := range []struct {
		path, method, peer, upstream, input, want string
		code, upstreamCode                        int
	}{
		{"/version", "GET", "127.0.0.1:1000", "/version", `{"ApiVersion":"1.52","Version":"28.0","secret":"PASSWORD"}`, `"ApiVersion":"1.52"`, 200, 200},
		{"/v1.52/containers/json?all=1", "GET", "127.0.0.1:1000", "/v1.52/containers/json?all=1", `[{"Id":"abc","Names":["/app"],"State":"running","Labels":{"token":"PASSWORD"}}]`, `"Names":["/app"]`, 200, 200},
		{"/v1.52/containers/app/json", "GET", "127.0.0.1:1000", "/v1.52/containers/app/json", `{"Id":"abc","Config":{"Image":"app:latest","Env":["TOKEN=PASSWORD"]},"State":{"Status":"running","Health":{"Status":"healthy","Log":[{"Output":"PASSWORD"}]}},"Mounts":[{"Source":"PASSWORD"}]}`, `"Health":{"Status":"healthy"}`, 200, 200},
		{"/v1.52/containers/abc/stats?stream=0", "GET", "127.0.0.1:1000", "/v1.52/containers/abc/stats?stream=0", `{"cpu_stats":{"cpu_usage":{"total_usage":9007199254740993},"system_cpu_usage":123,"online_cpus":4},"memory_stats":{"usage":200,"limit":1000,"stats":{"inactive_file":40,"secret":"PASSWORD"}},"name":"PASSWORD"}`, `9007199254740993`, 200, 200},
		{"/containers/app/json", "GET", "127.0.0.1:1000", "/containers/app/json", `{"message":"PASSWORD"}`, `Not Found`, 404, 404},
		{"/containers/app/json", "GET", "127.0.0.1:1000", "/containers/app/json", `{"Config":{"Image":{"secret":"PASSWORD"}}}`, `Bad Gateway`, 502, 200},
		{"/containers/app/archive?path=/", "GET", "127.0.0.1:1000", "", "", "Forbidden", 403, 0},
		{"/containers/app/logs", "GET", "127.0.0.1:1000", "", "", "Forbidden", 403, 0},
		{"/containers/app/export", "GET", "127.0.0.1:1000", "", "", "Forbidden", 403, 0},
		{"/containers/app/stats?stream=1", "GET", "127.0.0.1:1000", "", "", "Forbidden", 403, 0},
		{"/containers/app/stats?stream=0&stream=1", "GET", "127.0.0.1:1000", "", "", "Forbidden", 403, 0},
		{"/containers/app%2Fjson", "GET", "127.0.0.1:1000", "", "", "Forbidden", 403, 0},
		{"/containers/app/json", "POST", "127.0.0.1:1000", "", "", "Method Not Allowed", 405, 0},
		{"/version", "GET", "192.0.2.1:1000", "", "", "Forbidden", 403, 0},
	} {
		t.Run(tc.method+tc.path+tc.peer, func(t *testing.T) {
			calls := 0
			client := &http.Client{Transport: transportFunc(func(r *http.Request) (*http.Response, error) {
				calls++
				if r.URL.RequestURI() != tc.upstream || r.Method != "GET" || len(r.Header) != 0 {
					t.Fatalf("unexpected upstream request: %v", r)
				}
				return &http.Response{StatusCode: tc.upstreamCode, Body: io.NopCloser(strings.NewReader(tc.input)), Header: make(http.Header)}, nil
			})}
			req := httptest.NewRequest(tc.method, tc.path, nil)
			req.RemoteAddr = tc.peer
			req.Header.Set("Authorization", "PASSWORD")
			w := httptest.NewRecorder()
			facade(client, net.ParseIP("127.0.0.1")).ServeHTTP(w, req)
			if w.Code != tc.code || !strings.Contains(w.Body.String(), tc.want) || strings.Contains(w.Body.String(), "PASSWORD") {
				t.Fatalf("unexpected response %d %s", w.Code, w.Body.String())
			}
			if (tc.upstream == "" && calls != 0) || (tc.upstream != "" && calls != 1) {
				t.Fatalf("unexpected upstream calls %d", calls)
			}
		})
	}
}

// A deliberately narrow Docker API facade for ha-docker-monitor.
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"time"
)

const maxResponse = 8 << 20

var versionPrefix = regexp.MustCompile(`^/v[0-9]+\.[0-9]+`)
var containerPath = regexp.MustCompile(`^/containers/[A-Za-z0-9][A-Za-z0-9_.-]*/(json|stats)$`)

type version struct {
	APIVersion    string `json:"ApiVersion"`
	MinAPIVersion string `json:"MinAPIVersion"`
	Version       string `json:"Version"`
}
type listed struct {
	ID    string   `json:"Id"`
	Names []string `json:"Names"`
	State string   `json:"State"`
}
type health struct {
	Status string `json:"Status"`
}
type state struct {
	Status    string  `json:"Status"`
	StartedAt string  `json:"StartedAt"`
	Health    *health `json:"Health,omitempty"`
}
type config struct {
	Image string `json:"Image"`
}
type inspect struct {
	ID     string `json:"Id"`
	Config config `json:"Config"`
	State  state  `json:"State"`
}
type usage struct {
	Total *uint64 `json:"total_usage,omitempty"`
}
type cpu struct {
	Usage  *usage  `json:"cpu_usage,omitempty"`
	System *uint64 `json:"system_cpu_usage,omitempty"`
	Online *uint64 `json:"online_cpus,omitempty"`
}
type cache struct {
	Inactive      *uint64 `json:"inactive_file,omitempty"`
	TotalInactive *uint64 `json:"total_inactive_file,omitempty"`
}
type memory struct {
	Usage *uint64 `json:"usage,omitempty"`
	Limit *uint64 `json:"limit,omitempty"`
	Stats *cache  `json:"stats,omitempty"`
}
type stats struct {
	CPU    *cpu    `json:"cpu_stats,omitempty"`
	PreCPU *cpu    `json:"precpu_stats,omitempty"`
	Memory *memory `json:"memory_stats,omitempty"`
}

// Return a fixed upstream URL and a typed response projection, never a generic forwarding rule.
func route(u *url.URL) (string, any, bool) {
	if u.RawPath != "" || strings.Contains(u.EscapedPath(), "%") {
		return "", nil, false
	}
	path := versionPrefix.ReplaceAllString(u.Path, "")
	q, err := url.ParseQuery(u.RawQuery)
	if err != nil {
		return "", nil, false
	}
	switch {
	case path == "/version" && len(q) == 0:
		return u.Path, &version{}, true
	case path == "/containers/json" && validQuery(q, "all", "1", "true"):
		return u.Path + "?all=1", &[]listed{}, true
	case containerPath.MatchString(path) && strings.HasSuffix(path, "/json") && len(q) == 0:
		return u.Path, &inspect{}, true
	case containerPath.MatchString(path) && strings.HasSuffix(path, "/stats") && validQuery(q, "stream", "0", "false"):
		return u.Path + "?stream=0", &stats{}, true
	default:
		return "", nil, false
	}
}

func validQuery(q url.Values, key string, allowed ...string) bool {
	if len(q) == 0 {
		return true
	}
	if len(q) != 1 || len(q[key]) != 1 {
		return false
	}
	for _, value := range allowed {
		if q[key][0] == value {
			return true
		}
	}
	return false
}

func facade(client *http.Client, allowed net.IP) http.Handler {
	slots := make(chan struct{}, 32)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		host, _, err := net.SplitHostPort(r.RemoteAddr)
		if err != nil || !allowed.Equal(net.ParseIP(host)) {
			reject(w, http.StatusForbidden)
			return
		}
		if r.Method != http.MethodGet || r.ContentLength != 0 || len(r.TransferEncoding) != 0 || r.Header.Get("Upgrade") != "" {
			reject(w, http.StatusMethodNotAllowed)
			return
		}
		path, projection, ok := route(r.URL)
		if !ok {
			reject(w, http.StatusForbidden)
			return
		}
		select {
		case slots <- struct{}{}:
			defer func() { <-slots }()
		default:
			reject(w, http.StatusServiceUnavailable)
			return
		}
		req, err := http.NewRequestWithContext(r.Context(), http.MethodGet, "http://docker"+path, nil)
		if err != nil {
			reject(w, http.StatusBadGateway)
			return
		}
		resp, err := client.Do(req)
		if err != nil {
			reject(w, http.StatusBadGateway)
			return
		}
		defer resp.Body.Close()
		if resp.StatusCode != http.StatusOK {
			if resp.StatusCode == http.StatusNotFound {
				reject(w, http.StatusNotFound)
			} else {
				reject(w, http.StatusBadGateway)
			}
			return
		}
		raw, err := io.ReadAll(io.LimitReader(resp.Body, maxResponse+1))
		if err != nil || len(raw) > maxResponse || json.Unmarshal(raw, projection) != nil {
			reject(w, http.StatusBadGateway)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("Cache-Control", "no-store")
		_ = json.NewEncoder(w).Encode(projection)
	})
}

func reject(w http.ResponseWriter, code int) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(map[string]string{"message": http.StatusText(code)})
}

func main() {
	listen := flag.String("listen", "127.0.0.1:2376", "explicit listen address")
	peer := flag.String("allow-client", "127.0.0.1", "single allowed client IP; no forwarded headers are trusted")
	socket := flag.String("socket", "/var/run/docker.sock", "Docker Unix socket")
	cert := flag.String("tls-cert", "", "TLS certificate file")
	key := flag.String("tls-key", "", "TLS key file")
	flag.Parse()
	allowed := net.ParseIP(*peer)
	host, _, err := net.SplitHostPort(*listen)
	bind := net.ParseIP(host)
	if err != nil || allowed == nil || bind == nil || bind.IsUnspecified() || (bind.IsLoopback() != allowed.IsLoopback()) {
		log.Fatal("explicit non-wildcard IP bind and matching client IP required")
	}
	if (*cert == "") != (*key == "") || (!bind.IsLoopback() && *cert == "") {
		log.Fatal("remote listeners require TLS certificate and key")
	}
	transport := &http.Transport{
		DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
			return (&net.Dialer{Timeout: 3 * time.Second}).DialContext(ctx, "unix", *socket)
		},
		MaxConnsPerHost: 32, MaxIdleConnsPerHost: 32, IdleConnTimeout: 30 * time.Second,
	}
	client := &http.Client{Transport: transport, Timeout: 25 * time.Second, CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse }}
	srv := &http.Server{Addr: *listen, Handler: facade(client, allowed), ReadHeaderTimeout: 3 * time.Second, ReadTimeout: 5 * time.Second, WriteTimeout: 30 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 8192}
	log.Printf("Docker metrics facade listening on %s", *listen)
	if *cert != "" {
		err = srv.ListenAndServeTLS(*cert, *key)
	} else {
		err = srv.ListenAndServe()
	}
	log.Fatal(fmt.Errorf("server stopped: %w", err))
}

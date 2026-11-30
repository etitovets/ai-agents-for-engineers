// Stand-in for the VMS notification bus: prints every 2FA code it is asked to deliver.
package main

import (
	"encoding/json"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"os"
	"strconv"
	"strings"
)

const port = "9099"

type notification struct {
	Code      string `json:"code"`
	Channel   string `json:"channel"`
	Type      string `json:"type"`
	Recipient string `json:"recipient"`
}

func main() {
	slog.SetDefault(slog.New(slog.NewTextHandler(os.Stdout, nil)))

	addr := net.JoinHostPort("0.0.0.0", port)
	server := &http.Server{
		Addr:     addr,
		Handler:  http.HandlerFunc(handle),
		ErrorLog: slog.NewLogLogger(slog.Default().Handler(), slog.LevelError),
	}

	slog.Info("notification-bus catcher listening", "addr", addr)
	if err := server.ListenAndServe(); err != nil {
		slog.Error("listen", "err", err)
		os.Exit(1)
	}
}

func handle(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, fmt.Sprintf("Unsupported method ('%s')", r.Method), http.StatusNotImplemented)
		return
	}

	raw, err := readBody(r)
	if err != nil {
		http.Error(w, "invalid Content-Length", http.StatusBadRequest)
		return
	}

	body := strings.ToValidUTF8(string(raw), "\uFFFD")
	var note notification
	if strings.HasPrefix(strings.TrimSpace(body), "{") && json.Unmarshal(raw, &note) == nil {
		slog.Info("notification",
			"path", r.URL.RequestURI(),
			"code", note.Code,
			"channel", note.Channel,
			"type", note.Type,
			"to", note.Recipient,
			"payload", body,
		)
	} else {
		slog.Info("non-JSON body",
			"path", r.URL.RequestURI(),
			"body", body,
		)
	}

	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write([]byte(`{"status":"ok"}`))
}

func readBody(r *http.Request) ([]byte, error) {
	cl := strings.TrimSpace(r.Header.Get("Content-Length"))
	if cl == "" {
		return nil, nil
	}
	n, err := strconv.Atoi(cl)
	if err != nil || n < 0 {
		return nil, fmt.Errorf("invalid Content-Length")
	}
	return io.ReadAll(io.LimitReader(r.Body, int64(n)))
}

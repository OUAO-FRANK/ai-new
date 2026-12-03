package main

import (
	"database/sql"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestPublicSourceHidesUnpublishedSupportKnowledge(t *testing.T) {
	conn, err := sql.Open("sqlite", ":memory:")
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	if _, err := conn.Exec(`
        CREATE TABLE users (id TEXT, username TEXT, role TEXT, name TEXT);
        CREATE TABLE sessions (token TEXT, user_id TEXT, username TEXT, expires_at REAL);
        CREATE TABLE knowledge_editions (knowledge_id TEXT, edition_id TEXT);
        CREATE TABLE order_editions (order_id TEXT, edition_id TEXT);
        CREATE TABLE orders (id TEXT, user_id TEXT, status TEXT, started_at REAL, expires_at REAL);
        INSERT INTO users VALUES ('admin', 'admin', 'admin', '管理员'), ('customer','customer','customer','客户');
        INSERT INTO sessions VALUES ('admin-session','admin','admin',unixepoch()+60),
          ('customer-session','customer','customer',unixepoch()+60);
        INSERT INTO orders VALUES ('active','customer','active',unixepoch()-60,unixepoch()+60),
          ('expired','customer','active',unixepoch()-90,unixepoch()-60);
        INSERT INTO order_editions VALUES ('active','pro'),('expired','basic');
        INSERT INTO knowledge_editions VALUES ('k-legacy','basic'),
          ('support-faq-published','pro'),('support-faq-incomplete','pro'),('support-faq-published-r4','pro');
        CREATE TABLE knowledge_docs (id TEXT PRIMARY KEY, title TEXT, kind TEXT, content TEXT, keywords TEXT);
        CREATE TABLE support_knowledge_drafts (id TEXT PRIMARY KEY, status TEXT, published_knowledge_id TEXT);
        INSERT INTO knowledge_docs VALUES
          ('k-legacy', 'Legacy', 'faq', 'Public', '[]'),
          ('support-faq-incomplete', 'Review', 'faq', 'Hidden', '[]'),
          ('support-faq-published', 'Reviewed', 'faq', 'Public', '[]'),
          ('support-faq-published-r4', 'Correction', 'faq', 'Corrected', '[]'),
          ('support-faq-withdrawn', 'Historical', 'faq', 'Hidden', '[]'),
          ('support-faq-orphan', 'Orphan', 'faq', 'Hidden', '[]');
        INSERT INTO support_knowledge_drafts VALUES
          ('support-faq-incomplete', 'publishing', NULL),
          ('support-faq-published', 'publishing', 'support-faq-published'),
          ('support-faq-withdrawn', 'withdrawn', 'support-faq-withdrawn');
    `); err != nil {
		t.Fatal(err)
	}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/sources/{source_id}", publicSource(conn))
	for id, want := range map[string]int{
		"k-legacy":               http.StatusOK,
		"support-faq-published":  http.StatusOK,
		"support-faq-incomplete": http.StatusNotFound,
		"support-faq-withdrawn":  http.StatusNotFound,
		"support-faq-orphan":     http.StatusNotFound,
	} {
		t.Run(id, func(t *testing.T) {
			w := httptest.NewRecorder()
			req := httptest.NewRequest("GET", "/api/sources/"+id, nil)
			req.Header.Set("Authorization", "Bearer admin-session")
			mux.ServeHTTP(w, req)
			if w.Code != want {
				t.Fatalf("status = %d, want %d: %s", w.Code, want, w.Body.String())
			}
		})
	}

	for _, item := range []struct {
		token, id string
		want      int
	}{
		{"", "support-faq-published", 404},
		{"customer-session", "support-faq-published", 200},
		{"customer-session", "support-faq-published-r4", 404},
		{"customer-session", "support-faq-incomplete", 404},
		{"customer-session", "k-legacy", 404},
	} {
		w := httptest.NewRecorder()
		req := httptest.NewRequest("GET", "/api/sources/"+item.id, nil)
		if item.token != "" {
			req.Header.Set("Authorization", "Bearer "+item.token)
		}
		mux.ServeHTTP(w, req)
		if w.Code != item.want {
			t.Errorf("%s %s: got %d, want %d", item.token, item.id, w.Code, item.want)
		}
	}
	if _, err := conn.Exec("UPDATE support_knowledge_drafts SET status = 'published', published_knowledge_id = 'support-faq-published-r4' WHERE id = 'support-faq-published'"); err != nil {
		t.Fatal(err)
	}
	for id, want := range map[string]int{
		"support-faq-published":    http.StatusNotFound,
		"support-faq-published-r4": http.StatusOK,
	} {
		w := httptest.NewRecorder()
		req := httptest.NewRequest("GET", "/api/sources/"+id, nil)
		req.Header.Set("Authorization", "Bearer customer-session")
		mux.ServeHTTP(w, req)
		if w.Code != want {
			t.Errorf("%s after replacement: got %d, want %d", id, w.Code, want)
		}
	}
}

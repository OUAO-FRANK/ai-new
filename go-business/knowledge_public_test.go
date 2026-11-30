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
        CREATE TABLE knowledge_docs (id TEXT PRIMARY KEY, title TEXT, kind TEXT, content TEXT, keywords TEXT);
        CREATE TABLE support_knowledge_drafts (id TEXT PRIMARY KEY, status TEXT);
        INSERT INTO knowledge_docs VALUES
          ('k-legacy', 'Legacy', 'faq', 'Public', '[]'),
          ('support-faq-incomplete', 'Review', 'faq', 'Hidden', '[]'),
          ('support-faq-published', 'Reviewed', 'faq', 'Public', '[]'),
          ('support-faq-withdrawn', 'Historical', 'faq', 'Hidden', '[]'),
          ('support-faq-orphan', 'Orphan', 'faq', 'Hidden', '[]');
        INSERT INTO support_knowledge_drafts VALUES
          ('support-faq-incomplete', 'publishing'), ('support-faq-published', 'published'),
          ('support-faq-withdrawn', 'withdrawn');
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
			mux.ServeHTTP(w, httptest.NewRequest("GET", "/api/sources/"+id, nil))
			if w.Code != want {
				t.Fatalf("status = %d, want %d: %s", w.Code, want, w.Body.String())
			}
		})
	}
}

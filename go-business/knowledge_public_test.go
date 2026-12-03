package main

import (
	"database/sql"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestKnowledgeLibraryScopesAndCounts(t *testing.T) {
	conn, err := sql.Open("sqlite", ":memory:")
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	if _, err := conn.Exec(`
		CREATE TABLE users (id TEXT, username TEXT, role TEXT, name TEXT);
		CREATE TABLE sessions (token TEXT, user_id TEXT, username TEXT, expires_at REAL);
		INSERT INTO users VALUES ('admin','admin','admin','Administrator'), ('customer','customer','customer','Customer');
		INSERT INTO sessions VALUES ('a','admin','admin',unixepoch()+60), ('c','customer','customer',unixepoch()+60);
		CREATE TABLE catalog_products (id TEXT, name TEXT);
		CREATE TABLE catalog_editions (id TEXT, product_id TEXT, name TEXT);
		CREATE TABLE knowledge_editions (knowledge_id TEXT, edition_id TEXT);
		CREATE TABLE knowledge_docs (id TEXT, title TEXT, kind TEXT);
		CREATE TABLE support_knowledge_drafts (id TEXT, status TEXT, published_knowledge_id TEXT);
		INSERT INTO catalog_products VALUES ('postgresql','PostgreSQL'), ('redis','Redis');
		INSERT INTO catalog_editions VALUES ('pg-17','postgresql','17'), ('pg-18','postgresql','18'), ('redis-8','redis','8');
		INSERT INTO knowledge_docs VALUES ('z','A chapter','manual'), ('a','Z chapter','manual'),
			('u','Unassigned','manual'), ('r','Redis manual','manual'), ('support-faq-hidden','Hidden','faq');
		INSERT INTO support_knowledge_drafts VALUES ('support-faq-hidden','withdrawn','support-faq-hidden');
		INSERT INTO knowledge_editions VALUES ('z','pg-17'), ('z','pg-18'), ('a','pg-18'),
			('r','redis-8'), ('support-faq-hidden','pg-17');
	`); err != nil {
		t.Fatal(err)
	}

	read := func(handler http.HandlerFunc, target, token string, status int, out any) {
		t.Helper()
		w := httptest.NewRecorder()
		r := httptest.NewRequest("GET", target, nil)
		r.Header.Set("Authorization", "Bearer "+token)
		handler(w, r)
		if w.Code != status {
			t.Fatalf("%s: got %d, want %d: %s", target, w.Code, status, w.Body.String())
		}
		if out != nil {
			if err := json.Unmarshal(w.Body.Bytes(), out); err != nil {
				t.Fatal(err)
			}
		}
	}
	var library struct {
		Total, Unassigned int
		Products          []knowledgeLibraryProduct
		Editions          []knowledgeLibraryEdition
	}
	read(publicKnowledgeLibrary(conn), "/public/api/knowledge/library", "c", 403, nil)
	read(publicKnowledgeLibrary(conn), "/public/api/knowledge/library", "a", 200, &library)
	counts := make(map[string]int)
	for _, item := range library.Products {
		counts[item.ID] = item.Total
	}
	for _, item := range library.Editions {
		counts[item.ID] = item.Total
	}
	if library.Total != 4 || library.Unassigned != 1 || counts["postgresql"] != 2 || counts["pg-17"] != 1 || counts["pg-18"] != 2 || counts["redis"] != 1 {
		t.Fatalf("incorrect catalog counts: %+v %+v", library, counts)
	}
	for _, tc := range []struct {
		query     string
		total     int
		id        string
		numScopes int
	}{
		{"product_id=postgresql&edition_id=pg-18&sort=title&limit=1", 2, "z", 2},
		{"edition_id=pg-18&sort=title&limit=1&offset=1", 2, "a", 1},
		{"scope=unassigned", 1, "u", 0},
	} {
		var list struct {
			Total int
			Items []struct {
				ID         string
				EditionIDs []string `json:"edition_ids"`
			}
		}
		read(publicKnowledgeItems(conn), "/public/api/knowledge/items?include_scope=true&"+tc.query, "a", 200, &list)
		if list.Total != tc.total || len(list.Items) != 1 || list.Items[0].ID != tc.id || len(list.Items[0].EditionIDs) != tc.numScopes {
			t.Errorf("%s returned %+v", tc.query, list)
		}
	}
	read(publicKnowledgeItems(conn), "/public/api/knowledge/items?scope=unassigned&edition_id=pg-17", "a", 422, nil)
	read(publicKnowledgeItems(conn), "/public/api/knowledge/items?edition_id=pg-17", "c", 403, nil)
}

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

package main

import (
	"context"
	"database/sql"
	"net/http"
	"net/url"
	"regexp"
	"strings"
)

var catalogIDPattern = regexp.MustCompile(`^[a-z0-9][a-z0-9_-]{0,63}$`)

func knowledgeScopeFilter(q url.Values) (string, []any, bool) {
	product, edition := q.Get("product_id"), q.Get("edition_id")
	scope := q.Get("scope")
	if (q.Has("product_id") && !catalogIDPattern.MatchString(product)) ||
		(q.Has("edition_id") && !catalogIDPattern.MatchString(edition)) ||
		(q.Has("scope") && (scope != "unassigned" || product != "" || edition != "")) {
		return "", nil, false
	}
	if scope == "unassigned" {
		return " AND NOT EXISTS (SELECT 1 FROM knowledge_editions k WHERE k.knowledge_id = knowledge_docs.id)", nil, true
	}
	if product == "" && edition == "" {
		return "", nil, true
	}
	filter := ` AND EXISTS (
		SELECT 1 FROM knowledge_editions k JOIN catalog_editions e ON e.id = k.edition_id
		WHERE k.knowledge_id = knowledge_docs.id`
	args := make([]any, 0, 2)
	if product != "" {
		filter += " AND e.product_id = ?"
		args = append(args, product)
	}
	if edition != "" {
		filter += " AND e.id = ?"
		args = append(args, edition)
	}
	return filter + ")", args, true
}

type knowledgeLibraryProduct struct {
	ID    string `json:"id"`
	Name  string `json:"name"`
	Total int    `json:"total"`
}

type knowledgeLibraryEdition struct {
	knowledgeLibraryProduct
	ProductID string `json:"product_id"`
}

func publicKnowledgeLibrary(conn *sql.DB) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "private, no-store")
		if !knowledgeAdmin(w, r, conn) {
			return
		}
		rows, err := conn.QueryContext(r.Context(), `
			WITH listed AS (SELECT id FROM knowledge_docs WHERE `+visibleKnowledge+`),
				memberships AS (
					SELECT k.knowledge_id, k.edition_id, e.product_id
					FROM knowledge_editions k JOIN listed l ON l.id = k.knowledge_id
					JOIN catalog_editions e ON e.id = k.edition_id
				)
			SELECT 'total', '', '', '', COUNT(*) FROM listed
			UNION ALL
			SELECT 'unassigned', '', '', '', COUNT(*) FROM listed l
			WHERE NOT EXISTS (SELECT 1 FROM knowledge_editions k WHERE k.knowledge_id = l.id)
			UNION ALL
			SELECT 'product', p.id, '', p.name, COUNT(DISTINCT m.knowledge_id)
			FROM catalog_products p LEFT JOIN memberships m ON m.product_id = p.id
			GROUP BY p.id, p.name
			UNION ALL
			SELECT 'edition', e.id, e.product_id, e.name, COUNT(m.knowledge_id)
			FROM catalog_editions e LEFT JOIN memberships m ON m.edition_id = e.id
			GROUP BY e.id, e.product_id, e.name
		`)
		if err != nil {
			knowledgeFailure(w, err)
			return
		}
		defer rows.Close()
		total, unassigned := 0, 0
		products := []knowledgeLibraryProduct{}
		editions := []knowledgeLibraryEdition{}
		for rows.Next() {
			var kind, productID string
			var item knowledgeLibraryProduct
			if err := rows.Scan(&kind, &item.ID, &productID, &item.Name, &item.Total); err != nil {
				knowledgeFailure(w, err)
				return
			}
			switch kind {
			case "total":
				total = item.Total
			case "unassigned":
				unassigned = item.Total
			case "product":
				products = append(products, item)
			case "edition":
				editions = append(editions, knowledgeLibraryEdition{knowledgeLibraryProduct: item, ProductID: productID})
			}
		}
		if err := rows.Err(); err != nil {
			knowledgeFailure(w, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{
			"total": total, "unassigned": unassigned, "products": products, "editions": editions,
		})
	}
}

func addKnowledgeScopes(ctx context.Context, tx *sql.Tx, items []map[string]any) error {
	// The list API also accepts requests without pagination. Keep each query within the DB parameter limit.
	const batchSize = 100
	for start := 0; start < len(items); start += batchSize {
		batch := items[start:min(start+batchSize, len(items))]
		where := strings.Repeat("?,", len(batch)-1) + "?"
		args := make([]any, 0, len(batch))
		byID := make(map[string]map[string]any, len(batch))
		for _, item := range batch {
			id := item["id"].(string)
			args = append(args, id)
			item["edition_ids"] = []string{}
			byID[id] = item
		}
		rows, err := tx.QueryContext(ctx,
			"SELECT knowledge_id, edition_id FROM knowledge_editions WHERE knowledge_id IN ("+where+") ORDER BY edition_id", args...)
		if err != nil {
			return err
		}
		for rows.Next() {
			var id, edition string
			if err := rows.Scan(&id, &edition); err != nil {
				rows.Close()
				return err
			}
			item := byID[id]
			item["edition_ids"] = append(item["edition_ids"].([]string), edition)
		}
		err = rows.Err()
		rows.Close()
		if err != nil {
			return err
		}
	}
	return nil
}

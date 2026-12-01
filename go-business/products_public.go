package main

import (
	"database/sql"
	"net/http"
)

func publicPurchasedProducts(conn *sql.DB) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		user, ok := requireTicketUser(conn, w, r)
		if !ok {
			return
		}
		w.Header().Set("Cache-Control", "private, no-store")
		rows, err := conn.QueryContext(r.Context(), `
            SELECT o.id, COALESCE(e.id,''), COALESCE(p.name,''), COALESCE(e.name,o.product_tier),
                   o.status, o.started_at, o.expires_at
            FROM orders o LEFT JOIN order_editions oe ON oe.order_id=o.id
            LEFT JOIN catalog_editions e ON e.id=oe.edition_id
            LEFT JOIN catalog_products p ON p.id=e.product_id
            WHERE o.user_id=? ORDER BY o.expires_at DESC, o.id`, user.ID)
		if err != nil {
			publicOrderError(w, err)
			return
		}
		defer rows.Close()
		items := []map[string]any{}
		now := chatNow()
		for rows.Next() {
			var order, edition, product, version, status string
			var started, expires float64
			if err := rows.Scan(&order, &edition, &product, &version, &status, &started, &expires); err != nil {
				publicOrderError(w, err)
				return
			}
			items = append(items, map[string]any{
				"order_id": order, "edition_id": edition, "product": product, "version": version,
				"status": status, "expires_at": expires,
				"can_ask": edition != "" && status == "active" && started <= now && now < expires,
			})
		}
		if err := rows.Err(); err != nil {
			publicOrderError(w, err)
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"items": items})
	}
}

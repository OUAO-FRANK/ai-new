package tickets

import (
	"aibusiness/internal/db"
	"context"
	"database/sql"
	"strings"
)

type ListFilter struct {
	ConversationID             string
	UserID, Keyword, Direction string
	Statuses                   []string
	Page, Size                 int
	IncludeHandoffs            bool
}

func (r *Repository) Page(ctx context.Context, filter ListFilter) ([]map[string]any, int, error) {
	where := " WHERE 1=1"
	var args []any
	if filter.UserID != "" {
		where += " AND user_id = ?"
		args = append(args, filter.UserID)
	}
	if filter.ConversationID != "" {
		where += " AND id IN (SELECT ticket_id FROM conversation_tickets WHERE conversation_id = ?)"
		args = append(args, filter.ConversationID)
	}
	if len(filter.Statuses) > 0 {
		where += " AND status IN (?" + strings.Repeat(", ?", len(filter.Statuses)-1) + ")"
		for _, status := range filter.Statuses {
			args = append(args, status)
		}
	}
	if filter.Keyword != "" {
		where += " AND (LOWER(id) LIKE LOWER(?) ESCAPE '/' OR LOWER(description) LIKE LOWER(?) ESCAPE '/' OR LOWER(user_name) LIKE LOWER(?) ESCAPE '/')"
		keyword := "%" + strings.NewReplacer("/", "//", "%", "/%", "_", "/_").Replace(filter.Keyword) + "%"
		args = append(args, keyword, keyword, keyword)
	}
	result := []map[string]any{}
	tx, err := r.db.BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if err != nil {
		return nil, 0, err
	}
	defer tx.Rollback()

	var total int
	if err := tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM tickets"+where, args...).Scan(&total); err != nil {
		return nil, 0, err
	}
	if total == 0 || filter.Page-1 > (total-1)/filter.Size {
		return result, total, nil
	}
	direction := "DESC"
	if filter.Direction == "asc" {
		direction = "ASC"
	}
	order := "created_at " + direction + ", id ASC"
	if filter.Direction == "customer_reply_desc" {
		latest := `SELECT MAX(CASE WHEN reply.type = 'object' THEN
			CASE WHEN json_extract(reply.value, '$.source') = 'customer' THEN CAST(json_extract(reply.value, '$.at') AS REAL) END
			END) FROM json_each(CASE WHEN json_valid(tickets.replies) THEN tickets.replies ELSE '[]' END) AS reply`
		if db.IsMySQL(r.db) {
			latest = `SELECT MAX(reply_at) FROM JSON_TABLE(COALESCE(tickets.replies, JSON_ARRAY()), '$[*]'
				COLUMNS (reply_source VARCHAR(16) PATH '$.source' NULL ON EMPTY NULL ON ERROR,
				reply_at DOUBLE PATH '$.at' NULL ON EMPTY NULL ON ERROR)) AS replies_for_sort WHERE reply_source = 'customer'`
		}
		order = "COALESCE((" + latest + "), 0) DESC, " + order
	}
	rows, err := tx.QueryContext(ctx, ticketSelect+where+" ORDER BY "+order+" LIMIT ? OFFSET ?",
		append(args, filter.Size, (filter.Page-1)*filter.Size)...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	for rows.Next() {
		ticket, err := scanTicket(rows)
		if err != nil {
			return nil, 0, err
		}
		result = append(result, ticket.payload())
	}
	if err := rows.Err(); err != nil {
		return nil, 0, err
	}
	if err := rows.Close(); err != nil {
		return nil, 0, err
	}
	if filter.IncludeHandoffs && filter.ConversationID != "" && len(result) > 0 {
		if err := addHandoffMessages(ctx, tx, filter.ConversationID, result); err != nil {
			return nil, 0, err
		}
	}
	return result, total, nil
}

func addHandoffMessages(ctx context.Context, tx *sql.Tx, conversationID string, items []map[string]any) error {
	args := []any{conversationID}
	byID := make(map[string]map[string]any, len(items))
	for _, ticket := range items {
		id := ticket["id"].(string)
		args = append(args, id)
		byID[id] = ticket
	}
	rows, err := tx.QueryContext(ctx, `SELECT ticket_id, message_id FROM chat_handoffs
		WHERE conversation_id = ? AND message_id IS NOT NULL AND ticket_id IN (?`+
		strings.Repeat(", ?", len(items)-1)+") ORDER BY created_at, request_key", args...)
	if err != nil {
		return err
	}
	defer rows.Close()
	for rows.Next() {
		var id, messageID string
		if err := rows.Scan(&id, &messageID); err != nil {
			return err
		}
		if byID[id]["message_id"] == nil {
			byID[id]["message_id"] = messageID
		}
	}
	return rows.Err()
}

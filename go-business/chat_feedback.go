package main

import (
	"aibusiness/internal/db"
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"net/http"
	"strings"
	"unicode/utf8"
)

type answerRating struct {
	Action  string `json:"action"`
	Reason  string `json:"reason,omitempty"`
	Comment string `json:"comment,omitempty"`
}

func (r answerRating) valid() bool {
	if utf8.RuneCountInString(r.Comment) > 500 {
		return false
	}
	switch r.Action {
	case "helpful":
		return r.Reason == "" && r.Comment == ""
	case "unhelpful":
		switch r.Reason {
		case "", "wrong_answer", "steps_did_not_work", "off_topic", "other":
			return true
		}
	}
	return false
}

func (c publicChat) handleFeedback(w http.ResponseWriter, r *http.Request) {
	userID, err := c.userID(r)
	if err != nil {
		chatFailure(w, 500, "读取登录状态失败", err)
		return
	}
	if userID == "" {
		chatFailure(w, 401, "请先登录", nil)
		return
	}
	var req struct {
		MessageID string `json:"message_id"`
		answerRating
	}
	if json.NewDecoder(http.MaxBytesReader(w, r.Body, 8192)).Decode(&req) != nil {
		chatFailure(w, 422, "反馈内容不合法", nil)
		return
	}
	req.Comment = strings.TrimSpace(req.Comment)
	if req.MessageID == "" || len(req.MessageID) > 64 || !req.valid() {
		chatFailure(w, 422, "反馈内容不合法", nil)
		return
	}
	err = c.store.rateAnswer(r.Context(), userID, req.MessageID, req.answerRating)
	switch {
	case errors.Is(err, sql.ErrNoRows):
		chatFailure(w, 404, "消息不存在", nil)
	case err != nil:
		chatFailure(w, 500, "保存反馈失败", err)
	default:
		writeJSON(w, 200, map[string]any{"ok": true, "feedback": req.answerRating})
	}
}

func (s chatStore) rateAnswer(ctx context.Context, userID, id string, rating answerRating) error {
	tx, err := db.BeginWrite(ctx, s.write)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var messageID string
	err = tx.QueryRowContext(ctx, `
		SELECT m.id FROM messages AS m JOIN conversations AS c ON c.id = m.conversation_id
		WHERE m.id = ? AND c.user_id = ? AND m.role = 'assistant'`, id, userID).Scan(&messageID)
	if err != nil {
		return err
	}

	query := `INSERT INTO answer_ratings (message_id, action, reason, comment, created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?)`
	if db.IsMySQL(s.write) {
		query += ` ON DUPLICATE KEY UPDATE action = VALUES(action), reason = VALUES(reason),
			comment = VALUES(comment), updated_at = VALUES(updated_at)`
	} else {
		query += ` ON CONFLICT (message_id) DO UPDATE SET action = excluded.action, reason = excluded.reason,
			comment = excluded.comment, updated_at = excluded.updated_at`
	}
	now := chatNow()
	if _, err := tx.ExecContext(ctx, query, messageID, rating.Action, rating.Reason, rating.Comment, now, now); err != nil {
		return err
	}
	return tx.Commit()
}

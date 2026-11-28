package main

import (
	"database/sql"
	"encoding/json"
	"errors"
	"net/http"
)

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
		Action    string `json:"action"`
	}
	if json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096)).Decode(&req) != nil || len(req.MessageID) == 0 || len(req.MessageID) > 64 || (req.Action != "helpful" && req.Action != "unhelpful" && req.Action != "human") {
		chatFailure(w, 422, "反馈内容不合法", nil)
		return
	}
	var id string
	err = c.store.read.QueryRowContext(r.Context(), `SELECT m.id FROM messages m JOIN conversations c ON c.id=m.conversation_id WHERE m.id=? AND c.user_id=? AND m.role='assistant'`, req.MessageID, userID).Scan(&id)
	if errors.Is(err, sql.ErrNoRows) {
		chatFailure(w, 404, "消息不存在", nil)
		return
	}
	if err != nil {
		chatFailure(w, 500, "读取消息失败", err)
		return
	}
	_, err = c.store.write.ExecContext(r.Context(), `INSERT INTO answer_feedback (id, message_id, user_id, action, created_at) VALUES (?, ?, ?, ?, ?)`, chatRecordID(), id, userID, req.Action, chatNow())
	if err != nil {
		chatFailure(w, 500, "保存反馈失败", err)
		return
	}
	writeJSON(w, 200, map[string]bool{"ok": true})
}

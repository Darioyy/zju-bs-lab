-- 各个页面要用到的查询，在 seed.sql 的数据上试过之后再搬进后端
-- psql 里可以 \set uid 5 切换“当前用户”，再执行下面的语句


-- 我的申请（陈杰）
\set uid 5

SELECT r.id, r.type, r.title, r.status, r.current_step, r.total_steps, r.updated_at
FROM requests r
WHERE r.applicant_id = :uid
ORDER BY r.updated_at DESC;


-- 待我审批
-- 登录用户必须是当前节点的实际审批人。
\set uid 2

SELECT r.id, r.type, r.title, u.display_name AS applicant, r.current_step, r.submitted_at
FROM requests r
JOIN users u ON u.id = r.applicant_id
JOIN request_steps s ON s.request_id = r.id AND s.step = r.current_step
WHERE r.status = 'pending' AND r.applicant_id <> :uid AND s.approver_id = :uid
ORDER BY r.submitted_at;

-- 企业负责人孙明能看到张伟自己的请假（5 号）
\set uid 7
-- （重新执行上面那条查询）


-- 单据详情：主表 + 明细 + 审批历史
\set rid 2

SELECT r.*, e.reason, i.*, sum(i.amount) OVER () AS total
FROM requests r
JOIN expense_details e ON e.request_id = r.id
JOIN expense_items i ON i.request_id = r.id
WHERE r.id = :rid ORDER BY i.position;

SELECT a.round, a.step, s.approver_name AS approver, a.decision, a.comment, a.created_at
FROM approvals a
JOIN request_steps s ON s.request_id = a.request_id AND s.step = a.step
WHERE a.request_id = :rid
ORDER BY a.round, a.step;


-- 审批通过（2 号单，财务王芳审第 2 级），放在事务里
-- 页面上看到的版本号是 3。UPDATE 带上 version = 3：
-- 别人先审了，version 已经变了，这条更新 0 行，就不往下写审批记录，回滚并返回 409。
BEGIN;

UPDATE requests
SET status       = CASE WHEN current_step = total_steps THEN 'approved' ELSE 'pending' END,
    current_step = CASE WHEN current_step = total_steps THEN NULL ELSE current_step + 1 END,
    finished_at  = CASE WHEN current_step = total_steps THEN now() END,
    version      = version + 1,
    updated_at   = now()
WHERE id = 2 AND version = 3 AND status = 'pending' AND current_step = 2
RETURNING id, status, current_step, version;

INSERT INTO approvals (request_id, round, step, approver_id, decision)
VALUES (2, 1, 2, 4, 'approve');

ROLLBACK;  -- 只是演示，不真的改；想保留就换成 COMMIT


-- 这些操作数据库会直接拒绝（每条单独执行，都应该报错）
-- 驳回不写理由
INSERT INTO approvals (request_id, round, step, approver_id, decision) VALUES (1, 1, 1, 2, 'reject');
-- 同一轮同一级审两次（2 号单第 1 级已经有记录了）
INSERT INTO approvals (request_id, round, step, approver_id, decision) VALUES (2, 1, 1, 1, 'approve');
-- 请假天数超过日期跨度
UPDATE leave_details SET days = 3 WHERE request_id = 1;
-- 审批中却没有当前级
UPDATE requests SET current_step = NULL WHERE id = 1;

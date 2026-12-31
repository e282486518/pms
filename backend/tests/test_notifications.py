"""站内通知与评论 @ 提及测试。"""

from app import models
from app.database import SessionLocal
from app.services import notifications


def _login(client, phone: str, password: str = "123456") -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"phone": phone, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_extract_mentions_supports_chinese_and_skips_ai():
    db = SessionLocal()
    try:
        mentioned = notifications.extract_mentions(db, "@苏辰@陈屿 看一下，@AI 助手 不通知")
        assert [u.name for u in mentioned] == ["苏辰", "陈屿"]
        assert notifications.extract_mentions(db, "没有提及任何人") == []
    finally:
        db.close()


def test_comment_mentions_and_notifications(client):
    member = _login(client, "13800000002")  # 苏辰（id=2）
    assert client.get("/api/notifications", headers={"Authorization": "Bearer invalid"}).status_code == 401
    baseline = client.get("/api/notifications", headers=member).json()["unread"]

    project = client.post("/api/projects", json={"name": "通知测试项目", "status": "active"}).json()
    pid = project["id"]
    task = client.post("/api/tasks", json={"title": "通知测试任务", "project_id": pid, "assignee_id": 2}).json()
    tid = task["id"]

    # 管理员评论 @苏辰（中文姓名后紧跟正文）：只产生一条 mention 通知（同时是负责人也不重复）
    first = client.post(f"/api/tasks/{tid}/comments", json={"content": "@苏辰请看下这个验收标准"})
    assert first.status_code == 201, first.text
    # 管理员普通评论：提醒负责人（type=comment）
    second = client.post(f"/api/tasks/{tid}/comments", json={"content": "补充一下工时填写说明"})
    assert second.status_code == 201
    # 苏辰自己评论：@不存在的人 不产生通知；@林墨 通知管理员；@AI 助手 不通知内置 AI；自己评论不提醒自己
    self_comment = client.post(
        f"/api/tasks/{tid}/comments",
        headers=member,
        json={"content": "@不存在的人 @林墨 @AI 助手 自测"},
    )
    assert self_comment.status_code == 201

    data = client.get("/api/notifications", headers=member).json()
    assert data["unread"] == baseline + 2
    mine = [n for n in data["items"] if n["entity_type"] == "task" and n["entity_id"] == tid]
    assert len(mine) == 2
    mention = next(n for n in mine if n["type"] == "mention")
    assert mention["link"] == f"/tasks?open={tid}"
    assert "提到了你" in mention["title"] and mention["actor"]["name"] == "林墨"
    assert mention["is_read"] is False
    comment_notice = next(n for n in mine if n["type"] == "comment")
    assert "评论了" in comment_notice["title"] and comment_notice["is_read"] is False

    # 未读数量接口、仅未读筛选
    assert client.get("/api/notifications/unread-count", headers=member).json()["count"] == data["unread"]
    unread_only = client.get("/api/notifications", headers=member, params={"unread_only": True}).json()
    assert unread_only["total"] == data["unread"]
    assert all(n["is_read"] is False for n in unread_only["items"])

    # 标记单条已读
    read = client.post(f"/api/notifications/{mention['id']}/read", headers=member)
    assert read.status_code == 200 and read.json()["is_read"] is True
    assert client.get("/api/notifications/unread-count", headers=member).json()["count"] == data["unread"] - 1

    # 内置 AI 成员没有收到任何通知；管理员收到了苏辰评论中的 @提及
    db = SessionLocal()
    try:
        assert db.query(models.Notification).filter_by(user_id=5).count() == 0
        admin_notice = db.query(models.Notification).filter_by(user_id=1, entity_type="task", entity_id=tid).first()
        assert admin_notice is not None
        admin_notice_id = admin_notice.id
    finally:
        db.close()
    # 普通成员不能标记别人的通知
    assert client.post(f"/api/notifications/{admin_notice_id}/read", headers=member).status_code == 404

    # 全部已读
    all_read = client.post("/api/notifications/read-all", headers=member)
    assert all_read.status_code == 200
    assert client.get("/api/notifications/unread-count", headers=member).json()["count"] == 0

    # 清理项目（任务、评论、附件一并清理）
    assert client.delete(f"/api/projects/{pid}").status_code == 204
    # 清理本测试产生的通知，避免影响其他用例
    db = SessionLocal()
    try:
        db.query(models.Notification).filter(
            models.Notification.entity_type == "task",
            models.Notification.entity_id == tid,
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()

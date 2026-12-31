"""附件上传 / 列表 / 下载 / 删除测试。"""

import pytest

from app import models
from app.database import SessionLocal
from app.services import oss


def _fake_upload(data: bytes, filename, content_type):
    ext = oss.resolve_attachment_ext(filename) or "bin"
    key = f"pms/attachments/20260101/demo.{ext}"
    return f"https://pms-demo.oss-cn-hangzhou.aliyuncs.com/{key}", key


def test_attachment_upload_list_download_and_delete(client, monkeypatch):
    monkeypatch.setattr(oss, "upload_attachment", _fake_upload)
    monkeypatch.setattr(oss, "iter_download", lambda url: iter([b"hello ", b"attachment"]))
    deleted_keys: list[str] = []
    monkeypatch.setattr(oss, "delete_object_best_effort", lambda key: deleted_keys.append(key))

    content = b"hello attachment"
    resp = client.post(
        "/api/attachments",
        data={"entity_type": "project", "entity_id": "1"},
        files={"file": ("需求说明.txt", content, "text/plain")},
    )
    assert resp.status_code == 201, resp.text
    att = resp.json()
    att_id = att["id"]
    assert att["name"] == "需求说明.txt"
    assert att["entity_type"] == "project" and att["entity_id"] == 1
    assert att["size"] == len(content)
    assert att["content_type"] == "text/plain"
    assert att["uploader"]["name"] == "林墨"

    listed = client.get("/api/attachments", params={"entity_type": "project", "entity_id": 1})
    assert listed.status_code == 200
    assert any(item["id"] == att_id for item in listed.json()["items"])
    assert listed.json()["total"] == len(listed.json()["items"])

    downloaded = client.get(f"/api/attachments/{att_id}/download")
    assert downloaded.status_code == 200
    assert downloaded.content == content
    assert downloaded.headers["content-disposition"].startswith("attachment;")
    assert "filename*=UTF-8''" in downloaded.headers["content-disposition"]
    assert downloaded.headers["x-content-type-options"] == "nosniff"

    # 上传与删除写入操作日志（分类 attachment）
    logs = client.get("/api/audit-logs", params={"category": "attachment", "q": "需求说明.txt", "limit": 20}).json()
    assert any(item["action"] == "上传了附件" for item in logs["items"])

    assert client.delete(f"/api/attachments/{att_id}").status_code == 204
    assert deleted_keys and deleted_keys[0].endswith("demo.txt")
    assert client.get(f"/api/attachments/{att_id}/download").status_code == 404
    logs = client.get("/api/audit-logs", params={"category": "attachment", "q": "需求说明.txt", "limit": 20}).json()
    assert any(item["action"] == "删除了附件" for item in logs["items"])


def test_attachment_validation(client, monkeypatch):
    # 扩展名白名单
    assert oss.resolve_attachment_ext("report.PDF") == "pdf"
    assert oss.resolve_attachment_ext("demo.docx") == "docx"
    assert oss.resolve_attachment_ext("bad.exe") is None
    assert oss.resolve_attachment_ext("noext") is None

    monkeypatch.setattr(oss, "is_configured", lambda: True)
    with pytest.raises(oss.OSSError) as exc:
        oss.upload_attachment(b"x", "bad.exe", "application/octet-stream")
    assert exc.value.status_code == 400

    # 超过大小限制
    monkeypatch.setattr(oss, "MAX_ATTACHMENT_BYTES", 4)
    too_big = client.post(
        "/api/attachments",
        data={"entity_type": "project", "entity_id": "1"},
        files={"file": ("big.pdf", b"123456789", "application/pdf")},
    )
    assert too_big.status_code == 400
    assert "50MB" in too_big.json()["detail"]

    # 非法实体类型 / 不存在实体
    bad_type = client.post(
        "/api/attachments",
        data={"entity_type": "unknown", "entity_id": "1"},
        files={"file": ("a.pdf", b"%PDF", "application/pdf")},
    )
    assert bad_type.status_code == 400
    missing = client.post(
        "/api/attachments",
        data={"entity_type": "task", "entity_id": "999999"},
        files={"file": ("a.pdf", b"%PDF", "application/pdf")},
    )
    assert missing.status_code == 404


def test_attachments_removed_with_entity_delete(client, monkeypatch):
    monkeypatch.setattr(oss, "upload_attachment", _fake_upload)
    project = client.post("/api/projects", json={"name": "附件级联清理测试项目", "status": "active"}).json()
    pid = project["id"]
    resp = client.post(
        "/api/attachments",
        data={"entity_type": "project", "entity_id": str(pid)},
        files={"file": ("方案.pdf", b"%PDF-1.7", "application/pdf")},
    )
    assert resp.status_code == 201, resp.text
    assert client.delete(f"/api/projects/{pid}").status_code == 204

    db = SessionLocal()
    try:
        remaining = db.query(models.Attachment).filter_by(entity_type="project", entity_id=pid).count()
    finally:
        db.close()
    assert remaining == 0

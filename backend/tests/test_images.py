from app.services import oss

IMAGE_URL = "https://pms-demo.oss-cn-hangzhou.aliyuncs.com/pms/images/20261230/demo.png"
IMAGE_URL_2 = "https://pms-demo.oss-cn-hangzhou.aliyuncs.com/pms/images/20261230/demo-2.png"
MARKDOWN_IMAGE = f"![图片]({IMAGE_URL})"
MARKDOWN_CONTENT = f"**项目简介**\n\n{MARKDOWN_IMAGE}\n\n- 第一条说明\n- 第二条说明"


def test_markdown_content_with_full_image_url(client):
    project_resp = client.post(
        "/api/projects",
        json={"name": "Markdown图片验收项目", "description": MARKDOWN_CONTENT, "status": "active"},
    )
    assert project_resp.status_code == 201, project_resp.text
    project = project_resp.json()
    pid = project["id"]
    assert project["description"] == MARKDOWN_CONTENT
    assert IMAGE_URL in project["description"]

    req_resp = client.post(
        "/api/requirements",
        json={"title": "支持在内容中插入图片", "project_id": pid, "description": MARKDOWN_CONTENT},
    )
    assert req_resp.status_code == 201, req_resp.text
    req = req_resp.json()
    assert req["description"] == MARKDOWN_CONTENT
    assert "images" not in req

    task_resp = client.post(
        "/api/tasks",
        json={"title": "实现 Markdown 图片上传", "project_id": pid, "requirement_id": req["id"], "description": MARKDOWN_CONTENT},
    )
    assert task_resp.status_code == 201, task_resp.text
    task = task_resp.json()
    assert task["description"] == MARKDOWN_CONTENT

    bug_resp = client.post(
        "/api/bugs",
        json={"title": "图片显示异常", "project_id": pid, "description": MARKDOWN_CONTENT},
    )
    assert bug_resp.status_code == 201, bug_resp.text
    bug = bug_resp.json()
    assert bug["description"] == MARKDOWN_CONTENT

    # 更新内容时保留 Markdown 中的完整图片链接
    updated_text = f"{MARKDOWN_CONTENT}\n\n![第二张]({IMAGE_URL_2})"
    updated = client.patch(f"/api/tasks/{task['id']}", json={"description": updated_text})
    assert updated.status_code == 200, updated.text
    assert updated.json()["description"] == updated_text

    # 评论内容支持 Markdown 与图片
    comment_resp = client.post(f"/api/tasks/{task['id']}/comments", json={"content": f"看下截图：\n\n{MARKDOWN_IMAGE}"})
    assert comment_resp.status_code == 201, comment_resp.text
    comment = comment_resp.json()
    assert IMAGE_URL in comment["content"]

    detail = client.get(f"/api/tasks/{task['id']}").json()
    assert detail["description"] == updated_text
    assert IMAGE_URL in detail["comments"][-1]["content"]

    # 项目评论同样支持 Markdown 图片
    pc = client.post(f"/api/projects/{pid}/comments", json={"content": MARKDOWN_IMAGE})
    assert pc.status_code == 201, pc.text
    assert pc.json()["content"] == MARKDOWN_IMAGE
    project_comments = client.get(f"/api/projects/{pid}/comments").json()
    assert project_comments[-1]["content"] == MARKDOWN_IMAGE

    # 空评论仍应拒绝
    empty = client.post(f"/api/bugs/{bug['id']}/comments", json={"content": "   "})
    assert empty.status_code == 400


def test_upload_image_endpoint_returns_full_url(client, monkeypatch):
    def fake_upload(data, filename, content_type):
        assert data == b"\x89PNG\r\n\x1a\n"
        assert filename == "demo.png"
        return IMAGE_URL, "pms/images/20261230/demo.png"

    monkeypatch.setattr(oss, "upload_image", fake_upload)
    resp = client.post("/api/uploads/image", files={"file": ("demo.png", b"\x89PNG\r\n\x1a\n", "image/png")})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["url"] == IMAGE_URL
    assert body["key"] == "pms/images/20261230/demo.png"
    assert body["name"] == "demo.png"
    assert body["size"] == 8


def test_upload_rejects_oversize_file(client, monkeypatch):
    monkeypatch.setattr(oss, "MAX_IMAGE_BYTES", 4)
    resp = client.post("/api/uploads/image", files={"file": ("big.png", b"123456789", "image/png")})
    assert resp.status_code == 400
    assert "10MB" in resp.json()["detail"]

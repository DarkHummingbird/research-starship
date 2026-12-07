from __future__ import annotations


def test_project_contains_multiple_collections(client, auth):
    headers = auth("collection-user")
    project = client.post("/api/research/projects", json={"name": "多资料库课题"}, headers=headers).json()["data"]
    created = client.post(
        f"/api/research/projects/{project['id']}/collections",
        json={"name": "论文库"}, headers=headers,
    )
    assert created.status_code == 201, created.text
    collection = created.json()["data"]
    collections = client.get(f"/api/research/projects/{project['id']}/collections", headers=headers).json()["data"]["items"]
    assert any(item["id"] == collection["id"] for item in collections)

    document = client.post(
        f"/api/research/projects/{project['id']}/documents",
        files={"file": ("paper.md", "# 论文\n\n混合检索方法。".encode(), "text/markdown")},
        data={"confidentiality": "L1", "document_type": "tutorial", "collection_id": collection["id"]},
        headers=headers,
    )
    assert document.status_code == 201, document.text
    assert document.json()["data"]["collection_id"] == collection["id"]


def test_collection_profile_stats_filters_and_document_metadata(client, auth):
    headers = auth("collection-profile-user")
    project = client.post("/api/research/projects", json={"name": "知识库管理"}, headers=headers).json()["data"]
    created = client.post(
        f"/api/research/projects/{project['id']}/collections",
        json={
            "name": "论文库", "description": "检索增强方向", "tags": ["论文", "RAG"],
            "metadata_fields": [{"name": "年份", "type": "number", "options": []}],
        }, headers=headers,
    )
    assert created.status_code == 201, created.text
    collection = created.json()["data"]
    assert collection["description"] == "检索增强方向"
    assert collection["tags"] == ["论文", "RAG"]
    assert collection["metadata_fields"][0]["name"] == "年份"

    document = client.post(
        f"/api/research/projects/{project['id']}/documents",
        files={"file": ("paper.md", "# 论文\n\n混合检索方法。".encode(), "text/markdown")},
        data={"confidentiality": "L1", "document_type": "tutorial", "collection_id": collection["id"]},
        headers=headers,
    ).json()["data"]
    collections = client.get(f"/api/research/projects/{project['id']}/collections", headers=headers).json()["data"]["items"]
    current = next(item for item in collections if item["id"] == collection["id"])
    assert current["document_count"] == 1
    assert current["pending_count"] == 1
    assert current["approved_count"] == 0

    updated = client.patch(
        f"/api/research/collections/{collection['id']}",
        json={**collection, "name": "混合检索论文库", "description": "已更新描述", "tags": ["证据"]},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["name"] == "混合检索论文库"
    assert updated.json()["data"]["top_k"] == collection["top_k"]

    filtered = client.get(
        f"/api/research/projects/{project['id']}/documents?collection_id={collection['id']}", headers=headers,
    )
    assert [item["id"] for item in filtered.json()["data"]["items"]] == [document["id"]]
    metadata = client.patch(
        f"/api/research/documents/{document['id']}/metadata",
        json={"expected_version": 1, "metadata": {"年份": 2026, "主题": ["检索", "证据"]}}, headers=headers,
    )
    assert metadata.status_code == 200, metadata.text
    assert metadata.json()["data"]["metadata"] == {"年份": 2026, "主题": ["检索", "证据"]}
    assert metadata.json()["data"]["version"] == 1
    assert metadata.json()["data"]["status"] == "pending"

    approved = client.post(
        f"/api/research/documents/{document['id']}/review",
        json={"expected_version": 1, "approved": True}, headers=headers,
    )
    assert approved.status_code == 200, approved.text
    collections = client.get(f"/api/research/projects/{project['id']}/collections", headers=headers).json()["data"]["items"]
    current = next(item for item in collections if item["id"] == collection["id"])
    assert current["pending_count"] == 0
    assert current["approved_count"] == 1


def test_collection_rejects_invalid_metadata_schema(client, auth):
    headers = auth("collection-metadata-invalid-user")
    project = client.post("/api/research/projects", json={"name": "字段校验"}, headers=headers).json()["data"]
    response = client.post(
        f"/api/research/projects/{project['id']}/collections",
        json={"name": "论文库", "metadata_fields": [{"name": "类型", "type": "select", "options": []}]},
        headers=headers,
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_metadata_fields"


def test_misclassified_paper_can_be_reviewed_as_regular_document(client, auth):
    headers = auth("collection-document-type-user")
    project = client.post("/api/research/projects", json={"name": "普通资料审核"}, headers=headers).json()["data"]
    document = client.post(
        f"/api/research/projects/{project['id']}/documents",
        files={"file": ("game.md", "# 英雄图鉴\n\n赛季与技能说明。".encode(), "text/markdown")},
        data={"confidentiality": "L1", "document_type": "paper"}, headers=headers,
    ).json()["data"]
    assert document["analysis_status"] == "pending"
    changed = client.post(
        f"/api/research/documents/{document['id']}/document-type",
        json={"expected_version": 1, "document_type": "tutorial"}, headers=headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["analysis_status"] == "not_required"
    assert changed.json()["data"]["version"] == 1
    approved = client.post(
        f"/api/research/documents/{document['id']}/review",
        json={"expected_version": 1, "approved": True}, headers=headers,
    )
    assert approved.status_code == 200, approved.text

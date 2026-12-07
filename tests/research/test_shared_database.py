from __future__ import annotations


def test_project_can_share_another_projects_database(client, auth):
    headers = auth("shared-database-user")
    first = client.post("/api/research/projects", json={"name": "共享资料库"}, headers=headers).json()["data"]
    document = client.post(
        f"/api/research/projects/{first['id']}/documents",
        files={"file": ("shared.md", "# 共享说明\n\n共享资料库中的 BM25 权重为 0.05。".encode(), "text/markdown")},
        data={"confidentiality": "L1", "document_type": "tutorial"}, headers=headers,
    ).json()["data"]
    assert client.post(
        f"/api/research/documents/{document['id']}/review",
        json={"expected_version": 1, "approved": True}, headers=headers,
    ).status_code == 200

    second = client.post("/api/research/projects", json={"name": "使用方课题"}, headers=headers).json()["data"]
    updated = client.patch(
        f"/api/research/projects/{second['id']}",
        json={"shared_project_ids": [first["id"]]}, headers=headers,
    )
    assert updated.status_code == 200, updated.text

    response = client.post(
        f"/api/research/projects/{second['id']}/chat",
        json={"message": "BM25 的权重是多少？", "provider": "local", "query_confidentiality": "L1"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert first["id"] in result["scope_project_ids"]
    assert any(item["document_id"] == document["id"] for item in result["sources"])
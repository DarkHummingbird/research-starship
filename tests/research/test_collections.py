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
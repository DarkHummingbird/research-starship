from __future__ import annotations

import pytest

from app.research import service

DOC_A1 = "# 讲义一\n\n## 表面码基础\n表面码量子纠错通过稳定子测量检测错误。" + "稳定子测量是核心手段。" * 40
DOC_A2 = "# 讲义二\n\n## 译码流程\n表面码量子纠错依赖匹配译码器恢复逻辑态。" + "匹配译码是核心手段。" * 40
DOC_A3 = "# 讲义三\n\n## 容错阈值\n表面码量子纠错在阈值以下指数抑制逻辑错误。" + "阈值以下是安全区。" * 40
DOC_B1 = "# 外部讲义\n\n## 其他方案\n表面码量子纠错也用于离子阱实验平台。" + "离子阱是另一种载体。" * 40


@pytest.fixture
def research_dir(tmp_path, monkeypatch):
    path = tmp_path / "research-data"
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(path))
    return path


@pytest.fixture
def user(auth, research_dir):
    from app.data_access import user_scope

    uid = "collection-retrieval-user"
    with user_scope(uid):
        yield uid, auth(uid)


def create_project(client, user, name):
    _, headers = user
    response = client.post("/api/research/projects", json={"name": name}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def create_collection(client, user, project_id, name, **settings):
    _, headers = user
    response = client.post(
        f"/api/research/projects/{project_id}/collections",
        json={"name": name, **settings},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def upload(client, user, project_id, collection_id, content):
    _, headers = user
    response = client.post(
        f"/api/research/projects/{project_id}/documents",
        files={"file": ("notes.md", content.encode(), "text/markdown")},
        data={"confidentiality": "L2", "document_type": "tutorial", "collection_id": collection_id},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    document = response.json()["data"]
    reviewed = client.post(
        f"/api/research/documents/{document['id']}/review",
        json={"expected_version": document["version"], "approved": True},
        headers=headers,
    )
    assert reviewed.status_code == 200, reviewed.text
    return document


def ask(client, user, project_id, question, **extra):
    _, headers = user
    response = client.post(
        f"/api/research/projects/{project_id}/chat",
        json={"message": question, "provider": "local", **extra},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


@pytest.fixture
def scoped_project(client, user):
    project = create_project(client, user, "知识库检索课题")
    lexical = create_collection(
        client, user, project["id"], "讲义库", retrieval_mode="lexical", top_k=2,
    )
    default = create_collection(client, user, project["id"], "外部库")
    docs = {
        "a1": upload(client, user, project["id"], lexical["id"], DOC_A1),
        "a2": upload(client, user, project["id"], lexical["id"], DOC_A2),
        "a3": upload(client, user, project["id"], lexical["id"], DOC_A3),
        "b1": upload(client, user, project["id"], default["id"], DOC_B1),
    }
    return project, lexical, default, docs


def test_chat_applies_collection_top_k_and_retrieval_mode(client, user, scoped_project):
    project, lexical, _, docs = scoped_project
    result = ask(
        client, user, project["id"],
        "表面码量子纠错如何检测错误", collection_id=lexical["id"],
    )
    assert result["status"] == "answered"
    sources = result["sources"]
    assert 1 <= len(sources) <= 2
    assert {item["document_id"] for item in sources} <= {docs["a1"]["id"], docs["a2"]["id"], docs["a3"]["id"]}
    assert all(item["retrieval"] == "local-lexical-v1" for item in sources)
    note = result["query_plan"].get("scope_note", "")
    assert "《讲义库》" in note and "TopK 2" in note and "仅关键词检索" in note


def test_chat_without_collection_keeps_project_wide_default(client, user, scoped_project):
    project, _, _, docs = scoped_project
    result = ask(client, user, project["id"], "表面码量子纠错如何检测错误")
    assert result["status"] == "answered"
    assert 1 <= len(result["sources"]) <= 3
    assert "知识库《" not in result["query_plan"].get("scope_note", "")


def test_chat_rejects_missing_or_foreign_collection(client, user, scoped_project):
    project, _, _, _ = scoped_project
    _, headers = user
    other = create_project(client, user, "另一个课题")
    foreign = create_collection(client, user, other["id"], "别的库")
    for collection_id in ("col_missing", foreign["id"]):
        response = client.post(
            f"/api/research/projects/{project['id']}/chat",
            json={"message": "表面码量子纠错如何检测错误", "provider": "local", "collection_id": collection_id},
            headers=headers,
        )
        assert response.status_code == 404, response.text


def test_vector_mode_degrades_to_lexical_with_warning(client, user, monkeypatch):
    from app.research.local_components import LocalComponentError

    def unavailable(texts):
        raise LocalComponentError("embedding", "embedding unavailable")

    monkeypatch.setattr("app.research.local_components.embed_texts", unavailable)
    project = create_project(client, user, "仅向量课题")
    vector = create_collection(client, user, project["id"], "向量库", retrieval_mode="vector", top_k=3)
    upload(client, user, project["id"], vector["id"], DOC_A1)
    result = ask(client, user, project["id"], "表面码量子纠错如何检测错误", collection_id=vector["id"])
    assert result["status"] == "answered"
    assert "仅向量检索" in result["retrieval_warning"]
    assert "降级" in result["retrieval_warning"]
    assert result["sources"][0]["retrieval"] == "local-lexical-v1"


def test_vector_mode_ranks_by_vector_when_embedding_available(client, user):
    from app.research.local_components import component_status

    if not component_status()["embedding"]["available"]:
        pytest.skip("local embedding assets unavailable")
    project = create_project(client, user, "向量排序课题")
    vector = create_collection(client, user, project["id"], "向量库", retrieval_mode="vector", top_k=3)
    upload(client, user, project["id"], vector["id"], DOC_A1)
    result = ask(client, user, project["id"], "表面码量子纠错如何检测错误", collection_id=vector["id"])
    assert result["status"] == "answered"
    assert result["sources"][0]["retrieval"] == "bge-m3+vector"


def test_search_confirmed_scopes_rows_to_collection(client, user, scoped_project):
    uid, _ = user
    project, lexical, default, docs = scoped_project
    rows = service.search_confirmed(
        uid, project["id"], "表面码量子纠错", query_confidentiality="L2",
        limit=100, query_plan={}, collection_id=lexical["id"],
    )
    assert rows
    assert {row["document_id"] for row in rows} <= {docs["a1"]["id"], docs["a2"]["id"], docs["a3"]["id"]}
    rows_default = service.search_confirmed(
        uid, project["id"], "表面码量子纠错", query_confidentiality="L2",
        limit=100, query_plan={}, collection_id=default["id"],
    )
    assert {row["document_id"] for row in rows_default} == {docs["b1"]["id"]}
    with pytest.raises(service.ResearchError) as excinfo:
        service.search_confirmed(uid, project["id"], "表面码量子纠错", collection_id="col_nope")
    assert excinfo.value.code == "collection_not_found"

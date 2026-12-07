from __future__ import annotations

import pytest

from app.research import service

DOC = "# 检索规则\n\n## 确认流程\n只有已确认的资料才能进入正式检索；确认前不会进入检索。" + "人工核对是必要步骤。" * 40


@pytest.fixture
def research_dir(tmp_path, monkeypatch):
    path = tmp_path / "research-data"
    monkeypatch.setenv("RESEARCH_DATA_DIR", str(path))
    return path


@pytest.fixture
def user(auth, research_dir):
    from app.data_access import user_scope

    uid = "unanswerable-user"
    with user_scope(uid):
        yield uid, auth(uid)


def _setup(client, user):
    _, headers = user
    project = client.post("/api/research/projects", json={"name": "拒答课题"}, headers=headers).json()["data"]
    response = client.post(
        f"/api/research/projects/{project['id']}/documents",
        files={"file": ("rules.md", DOC.encode(), "text/markdown")},
        data={"confidentiality": "L2", "document_type": "tutorial"},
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
    return project, document


def _ask(client, user, project_id, question):
    _, headers = user
    response = client.post(
        f"/api/research/projects/{project_id}/chat",
        json={"message": question, "provider": "local"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_weak_evidence_refuses_to_answer(client, user, monkeypatch):
    project, _ = _setup(client, user)
    monkeypatch.setattr(service, "_weak_evidence", lambda matches, query: True)
    result = _ask(client, user, project["id"], "资料确认后才能进入正式检索吗？")
    assert result["status"] == "answered"
    assert result["model"] == "insufficient-evidence-v1"
    assert "无法可靠回答" in result["answer"]
    assert result["sources"]
    assert "词面重合很少" in result["query_plan"].get("retrieval_warning", "")


def test_unrelated_question_is_refused_or_reports_no_evidence(client, user):
    project, _ = _setup(client, user)
    result = _ask(client, user, project["id"], "quantum decoherence in superconducting qubits")
    assert result["status"] == "answered"
    if result["sources"]:
        assert result["model"] == "insufficient-evidence-v1"
        assert "无法可靠回答" in result["answer"]
    else:
        assert "未找到可核验证据" in result["answer"]


def test_related_question_still_answers_normally(client, user):
    project, _ = _setup(client, user)
    result = _ask(client, user, project["id"], "资料确认后才能进入正式检索吗？")
    assert result["status"] == "answered"
    assert result["model"] == "local-extractive-v1"
    assert "根据已确认资料" in result["answer"]

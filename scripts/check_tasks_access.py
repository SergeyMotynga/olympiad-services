"""Сквозная проверка на свежем тестовом стенде Compose. Временно останавливает Access."""

import json
import os
import secrets
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

ACCESS = "http://127.0.0.1:8001"
TASKS = "http://127.0.0.1:8002"


def request(url, token=None, body=None, *, status=200, method=None, key=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    data = json.dumps(body).encode() if body is not None else None
    try:
        response = urlopen(Request(url, data, headers, method=method), timeout=10)
    except HTTPError as error:
        response = error
    with response:
        assert response.status == status, (url, response.status, status)
        if response.headers.get_content_type() == "application/pdf":
            return response.headers.get("Location"), response.read()
        if response.status != 204:
            return json.load(response)


def compose(*args, stdin=None):
    return subprocess.run(
        ["docker", "compose", *args], input=stdin, text=True, check=True, stdout=subprocess.PIPE
    ).stdout.strip()


def main():
    if "--existing-admin" in sys.argv:
        password = os.environ["CABINET_TEST_PASSWORD"]
    else:
        password = secrets.token_hex(24)
        compose(
            "exec", "-T", "access", "python", "-m", "olympiad_access.bootstrap",
            "--login", "test.admin", "--password-stdin", stdin=password + "\n",
        )

    def login(name):
        return request(ACCESS + "/auth/login", body={"login": name, "password": password})[
            "access_token"
        ]

    admin = login("test.admin")
    operations = request(ACCESS + "/permissions", admin)
    assert {op["code"] for op in operations if op["service_code"] == "tasks"} == {
        "tasks:list",
        "tasks:create",
        "tasks:update",
        "tasks:print",
    }
    roles = {r["code"]: r["id"] for r in request(ACCESS + "/roles", admin)}
    permissions = f"{ACCESS}/roles/{roles['author']}/permissions"
    request(permissions, admin, {"grant": ["tasks:list", "tasks:create"]}, method="PATCH")
    for role in ("author", "representative"):
        request(
            ACCESS + "/accounts",
            admin,
            {"login": role, "password": password, "role_id": roles[role]},
            status=201,
        )
    author, representative = login("author"), login("representative")
    catalog = TASKS + "/tasks"
    body = {"statement": "2 + 2", "answer": "4"}
    task = request(catalog, author, body, status=201)
    assert task["author_id"] == request(ACCESS + "/auth/me", author)["account_id"]
    request(catalog, representative, body, status=404)
    assert request(catalog, author) == [task]

    issue = TASKS + "/print-sets"
    selection = {"team_number": 12, "format": "domino", "task_ids": [task["id"]]}
    key = str(uuid4())
    location, pdf = request(issue, admin, selection, key=key, status=201)
    assert pdf.startswith(b"%PDF") and location == "/print-sets/" + key
    assert request(issue, admin, selection, key=key, status=201) == (location, pdf)
    assert (
        compose(
            "exec", "-T", "tasks-print-cache", "redis-cli", "EXISTS", "tasks-print:pdf:v1:" + key
        )
        == "1"
    )
    download = TASKS + location + "/pdf"
    request(permissions + "/tasks:print", admin, method="PUT", status=204)
    assert request(download, author)[1] == pdf
    request(permissions + "/tasks:list", admin, method="DELETE", status=204)
    request(catalog, author, status=404)
    request(issue, author, selection, key=key, status=404)
    assert request(download, author)[1] == pdf
    request(permissions + "/tasks:list", admin, method="PUT", status=204)
    assert request(issue, author, selection, key=key, status=201) == (location, pdf)
    request(permissions + "/tasks:print", admin, method="DELETE", status=204)
    request(download, author, status=404)
    request(issue, author, selection, key=key, status=404)

    denied, unavailable = str(uuid4()), str(uuid4())
    request(issue, representative, selection, key=denied, status=404)
    request(TASKS + "/ready")
    compose("pause", "access")
    try:
        request(TASKS + "/live")
        request(TASKS + "/ready", status=503)
        request(catalog, author, body, status=503)
        request(download, admin, status=503)
        request(issue, admin, selection, key=unavailable, status=503)
    finally:
        compose("unpause", "access")
    assert request(catalog, author) == [task]
    request(TASKS + "/ready")
    if os.getenv("CHECK_PRINT_BROWSER") == "1":
        subprocess.run(
            ["node", "check-recovery.mjs"], cwd="frontend/tasks-print",
            input=password, text=True, check=True, timeout=90,
        )
    for missing in (denied, unavailable):
        request(issue + "/" + missing, admin, status=404)
    print("Access + Tasks: OK")
    if "--with-submissions" in sys.argv:
        from check_submissions import check_submissions

        check_submissions(admin, representative, roles, task, request, compose)


if __name__ == "__main__":
    main()

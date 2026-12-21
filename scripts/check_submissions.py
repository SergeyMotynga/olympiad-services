from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import uuid4

import httpx
import pypdfium2
import zxingcpp


def check_submissions(admin, representative, roles, task, request, compose):
    access = "http://127.0.0.1:8001"
    printing = "http://127.0.0.1:8002"
    intake = "http://127.0.0.1:8003"
    for host in (access, printing, intake):
        assert request(host + "/live") == {"status": "alive"}
        assert request(host + "/ready") == {"status": "ready"}
    permissions = f"{access}/roles/{roles['representative']}/permissions"
    rights = ["submissions:list", "submissions:create", "submissions:update"]
    request(permissions, admin, {"grant": rights}, method="PATCH")
    period = {"deadline": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}
    request(intake + "/periods", representative, period, status=404)
    request(intake + "/periods", admin, period, status=201)
    _, pdf = request(
        printing + "/print-sets",
        admin,
        {"team_number": 17, "format": "standard", "task_ids": [task["id"]]},
        status=201,
    )
    with pypdfium2.PdfDocument(pdf) as doc:
        page = doc[0]
        bitmap = page.render(scale=3)
        photo = bitmap.to_pil()
        qr = zxingcpp.read_barcode(photo).text
        stream = BytesIO()
        photo.save(stream, format="JPEG", quality=90)
        bitmap.close()
        page.close()
    url = intake + "/submissions"
    headers = {"Authorization": f"Bearer {representative}"}

    def send(key):
        return httpx.post(
            url,
            data={"qr": qr},
            files={"photo": ("answer.jpg", stream.getvalue())},
            headers={**headers, "Idempotency-Key": key},
            timeout=10,
        )

    def correct():
        return httpx.patch(
            url + "/" + key,
            headers=headers,
            data={"revision": 1, "team_number": 18},
            timeout=10,
        )

    key = str(uuid4())
    receipt = send(key)
    assert receipt.status_code == 201, receipt.status_code
    row = receipt.json()
    assert row["status"] == "accepted" and row["task_id"] == task["id"]
    assert send(key).json() == row
    assert send(str(uuid4())).status_code == 409
    assert request(url + "/lookup", representative, {"qr": qr}) == {"accepted": True}
    request(permissions + "/submissions:update", admin, method="DELETE", status=204)
    assert correct().status_code == 404
    request(permissions + "/submissions:update", admin, method="PUT", status=204)
    request(permissions + "/submissions:list", admin, method="DELETE", status=204)
    assert send(key).status_code == 404
    assert send(str(uuid4())).status_code == 404
    assert correct().status_code == 404
    request(permissions + "/submissions:list", admin, method="PUT", status=204)
    for service in ("access", "tasks-print"):
        compose("pause", service)
        try:
            assert request(intake + "/live") == {"status": "alive"}
            request(intake + "/ready", status=503)
            if service == "tasks-print":
                retry = send(key)
                assert retry.status_code == 201 and retry.json() == row
                assert send(str(uuid4())).status_code == 503
            else:
                assert send(key).status_code == 503
            assert correct().status_code == 503
        finally:
            compose("unpause", service)
    assert request(url, representative) == [row]
    assert correct().json()["team_number"] == 18
    snapshot = compose("run", "--rm", "before-migrations", "regular")
    assert "Связи приёма проверены" in snapshot, snapshot
    print("Access + Tasks + Submissions: OK")

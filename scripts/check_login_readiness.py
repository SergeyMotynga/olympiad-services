import json
import os
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def check(path, expected, *, token=None, login=False):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if login:
        data = json.dumps({
            "login": "test.admin",
            "password": os.environ["CABINET_TEST_PASSWORD"],
        }).encode()
    try:
        response = urlopen(Request("http://127.0.0.1:8001" + path, data, headers), timeout=12)
    except HTTPError as error:
        response = error
    with response:
        print(path, response.status)
        assert response.status == expected
        return json.load(response) if expected == 200 and login else None


def main():
    check("/ready/login", 200)
    token = check("/auth/login", 200, login=True)["access_token"]
    try:
        subprocess.run(["docker", "compose", "stop", "access-cache"], check=True)
        check("/live", 200)
        check("/ready", 200)
        check("/ready/login", 503)
        check("/auth/login", 503, login=True)
        check("/auth/me", 200, token=token)
    finally:
        subprocess.run(
            ["docker", "compose", "up", "-d", "--wait", "--no-deps", "access-cache"], check=True
        )
    check("/ready/login", 200)
    check("/auth/me", 200, token=token)
    check("/auth/login", 200, login=True)


if __name__ == "__main__":
    main()

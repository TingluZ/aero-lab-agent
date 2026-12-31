"""Check a deployed demo from outside: guest isolation, guest restrictions, and several
predictions at once. Standard library only, so it runs anywhere Python 3.12 does:

    cd backend
    uv run python scripts/smoke_demo.py --api https://aero-api-....run.app

Guest checks need guest access on and the bot check off (GUEST_ENABLED=true, no
TURNSTILE_SECRET_KEY): a script can't pass Cloudflare Turnstile. They create two guest sessions
and one surrogate case. The load check signs in as an admin (the password is read without
echo), sends --parallel new-airfoil predictions at once and reports each one's time; watch the
service's memory in the Cloud Run console while it runs. Everything the script creates is
deleted at the end. docs/deploy.md, step 10.
"""

import argparse
import getpass
import json
import random
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

failures: list[str] = []


class Api:
    def __init__(self, base: str, token: str | None = None):
        self.base = base.rstrip("/") + "/api"
        self.token = token

    def call(self, method: str, path: str, body=None, raw: bytes | None = None, ctype=None):
        """(HTTP status, app code, data). The API answers refusals with HTTP 200 and an error
        code in the body, and FastAPI's own errors (401, 404, 422) with an HTTP status."""
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        headers = {"Content-Type": ctype or "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=300) as res:  # noqa: S310 (given URL)
                status, text = res.status, res.read()
        except urllib.error.HTTPError as exc:
            status, text = exc.code, exc.read()
        try:
            payload = json.loads(text)
        except ValueError:
            payload = {}
        return status, payload.get("code", status), payload.get("data")

    def ok(self, method: str, path: str, body=None):
        status, code, data = self.call(method, path, body)
        if status != 200 or code != 200:
            raise SystemExit(f"{method} {path} failed: HTTP {status}, code {code}")
        return data


def expect_refused(label: str, result: tuple) -> None:
    status, code, _ = result
    refused = status >= 400 or code != 200
    print(f"  {'ok  ' if refused else 'FAIL'} {label}: HTTP {status}, code {code}")
    if not refused:
        failures.append(label)


def new_airfoil() -> str:
    # a random four-digit section inside the training range, so the cache can't answer it
    return f"NACA {random.randint(1, 5)}{random.randint(3, 5)}{random.randint(10, 18):02d}"


def guest_checks(base: str) -> None:
    print("Guest isolation and restrictions")
    sessions = []
    for _ in range(2):
        data = Api(base).ok("POST", "/auth/guest", {})
        sessions.append(Api(base, data["token"]))
    a, b = sessions
    study = a.ok("POST", "/studies", {"name": "smoke test (guest A)"})
    case = a.ok(
        "POST",
        f"/studies/{study['id']}/cases",
        {"airfoil": "NACA 2412", "aoa_deg": 4, "u_inf": 50},
    )
    s, c = study["id"], case["id"]
    print(f"  guest A made study {s} and case {c}")

    seen = b.ok("GET", "/studies")
    seen = seen.get("list", seen) if isinstance(seen, dict) else seen
    leaked = [x for x in seen or [] if x.get("id") == s]
    print(f"  {'FAIL' if leaked else 'ok  '} guest B's study list leaves out A's study")
    if leaked:
        failures.append("guest B lists A's study")
    expect_refused("B reads A's cases", b.call("GET", f"/studies/{s}/cases"))
    expect_refused("B reads A's case", b.call("GET", f"/cases/{c}"))
    expect_refused("B reads A's field", b.call("GET", f"/cases/{c}/field"))
    expect_refused("B reads A's CFD run", b.call("GET", f"/cases/{c}/convergence"))
    expect_refused("B reads A's messages", b.call("GET", f"/studies/{s}/messages"))
    expect_refused("B renames A's study", b.call("PUT", f"/studies/{s}", {"name": "x"}))
    expect_refused(
        "B adds a case to A's study",
        b.call("POST", f"/studies/{s}/cases", {"airfoil": "NACA 0012", "aoa_deg": 2, "u_inf": 30}),
    )
    expect_refused("B deletes A's study", b.call("DELETE", f"/studies/{s}"))

    expect_refused("guest starts an OpenFOAM run", a.call("POST", f"/cases/{c}/verify", {}))
    boundary = uuid.uuid4().hex
    upload = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\n'
        f"Content-Type: image/png\r\n\r\nx\r\n--{boundary}--\r\n"
    ).encode()
    expect_refused(
        "guest uploads a file",
        a.call(
            "POST", "/files/upload", raw=upload, ctype=f"multipart/form-data; boundary={boundary}"
        ),
    )
    expect_refused("guest opens Costs", a.call("GET", "/admin/costs"))
    expect_refused("guest lists users", a.call("GET", "/user/list"))
    expect_refused(
        "guest changes a password",
        a.call("PUT", "/user/password", {"old_password": "x", "new_password": "longer-pass-1"}),
    )
    expect_refused(
        "anyone registers",
        Api(base).call(
            "POST",
            "/auth/register",
            {"username": f"smoke-{uuid.uuid4().hex[:8]}", "password": "smoke-test-pass-1"},
        ),
    )
    a.ok("DELETE", f"/studies/{s}")
    print("  guest A's study deleted (the guest accounts expire on their own)")


def load_check(base: str, parallel: int) -> None:
    print(f"\n{parallel} new-airfoil predictions at once, as admin")
    username = input("  admin username: ")
    password = getpass.getpass("  admin password: ")
    data = Api(base).ok("POST", "/auth/login", {"username": username, "password": password})
    admin = Api(base, data["token"])
    study = admin.ok("POST", "/studies", {"name": "smoke test (load)"})
    foils = list(dict.fromkeys(new_airfoil() for _ in range(parallel * 3)))[:parallel]

    def one(foil: str):
        t0 = time.perf_counter()
        status, code, _ = admin.call(
            "POST", f"/studies/{study['id']}/cases", {"airfoil": foil, "aoa_deg": 4, "u_inf": 50}
        )
        return foil, status, code, time.perf_counter() - t0

    with ThreadPoolExecutor(parallel) as pool:
        for foil, status, code, seconds in pool.map(one, foils):
            good = status == 200 and code == 200
            mark = "ok  " if good else "FAIL"
            print(f"  {mark} {foil}: {seconds:5.1f} s (HTTP {status}, code {code})")
            if not good:
                failures.append(f"prediction {foil}")
    admin.ok("DELETE", f"/studies/{study['id']}")
    print("  load-test study deleted")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", required=True, help="the API's address, from $API")
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--skip-guests", action="store_true")
    parser.add_argument("--skip-load", action="store_true")
    args = parser.parse_args()

    config = Api(args.api).ok("GET", "/auth/config")
    print(
        f"guest access {'on' if config['guest_enabled'] else 'off'}, "
        f"bot check {'on' if config['turnstile_site_key'] else 'off'}, "
        f"sign-up {'open' if config['signup_open'] else 'closed'}\n"
    )
    if not args.skip_guests:
        if not config["guest_enabled"] or config["turnstile_site_key"]:
            print("Guest checks skipped: they need guest access on and the bot check off.")
        else:
            guest_checks(args.api)
    if not args.skip_load:
        load_check(args.api, args.parallel)
    print(f"\n{'All checks passed.' if not failures else 'Failed: ' + ', '.join(failures)}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()

"""Exercise local Supabase Auth, PostgREST and RLS with two disposable identities."""

import json
import os
import secrets
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from psycopg.conninfo import conninfo_to_dict

LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def sample_case(owner):
    """A case with at least one published document header in this checkpoint."""
    row = owner.execute(
        "SELECT case_id FROM public.monitor_case_first_pages ORDER BY case_id,version_id LIMIT 1"
    ).fetchone()
    if not row:
        raise ValueError("Import a checkpoint with published Danish or English document headers first")
    return row[0]


def main():
    api = os.environ["NEXT_PUBLIC_SUPABASE_URL"].rstrip("/")
    key = os.environ["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"]
    dsn = os.environ["MONITOR_DATABASE_URL"]
    if urlparse(api).hostname not in LOOPBACK or conninfo_to_dict(dsn).get("host") not in LOOPBACK:
        raise ValueError("This test creates two temporary users in a local Supabase stack only")

    def request(path, token=None, body=None, expected=200, verb=None, key_override=None):
        headers = {"apikey": key_override or key, "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = None if body is None else json.dumps(body).encode()
        req = Request(api + path, data=data, headers=headers, method=verb)
        try:
            with urlopen(req, timeout=15) as response:
                status = response.status
                result = response.read()
        except HTTPError as err:
            status = err.code
            result = b""
        if status not in (expected if isinstance(expected, tuple) else (expected,)):
            raise AssertionError(f"{path.split('?')[0]} returned HTTP {status}, expected {expected}")
        return json.loads(result) if result else None

    users = []
    with psycopg.connect(dsn, autocommit=True) as owner:
        case = sample_case(owner)
        try:
            for _ in range(2):
                credentials = {
                    "email": f"eulm-{uuid4().hex}@example.org",
                    "password": secrets.token_urlsafe(32),
                }
                admin_key = os.environ["SUPABASE_TEST_ADMIN_KEY"]
                user = request(
                    "/auth/v1/admin/users",
                    token=admin_key,
                    key_override=admin_key,
                    body={**credentials, "email_confirm": True},
                )
                users.append(user["id"])
                auth = request("/auth/v1/token?grant_type=password", body=credentials)
                if len(users) == 1:
                    first = auth["access_token"]
                else:
                    second = auth["access_token"]
            base = "/rest/v1/"
            req = {"case_id": case}
            request(base + "monitor_watches", first, req, 201)
            mine = base + "monitor_my_cases?select=case_id"
            if request(mine, first) != [req] or request(mine, second) != []:
                raise AssertionError("User isolation failed")
            request(base + "monitor_watches", second, {**req, "user_id": users[0]}, 403)
            headers = base + "monitor_case_first_pages?select=version_id,language,body&case_id=eq." + quote(case)
            found = request(headers, second)
            if not found or any(len(row["body"]) > 4000 for row in found):
                raise AssertionError("No document header, or a header longer than its first 4,000 characters")
            request(headers, expected=(401, 403))
            print(
                "Two Supabase Auth sessions, private watches, document headers and anonymous denial passed."
            )
        finally:
            owner.execute("DELETE FROM auth.users WHERE id=ANY(%s::uuid[])", (users,))


if __name__ == "__main__":
    main()

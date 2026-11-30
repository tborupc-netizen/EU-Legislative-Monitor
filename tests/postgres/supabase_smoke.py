"""Exercise local Supabase Auth, PostgREST and RLS with two disposable identities."""

import json
import os
import secrets
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from psycopg.conninfo import conninfo_to_dict

LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def main():
    api = os.environ["NEXT_PUBLIC_SUPABASE_URL"].rstrip("/")
    key = os.environ["NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"]
    dsn = os.environ["MONITOR_DATABASE_URL"]
    if urlparse(api).hostname not in LOOPBACK or conninfo_to_dict(dsn).get("host") not in LOOPBACK:
        raise ValueError("This test creates two temporary users in a local Supabase stack only")

    def request(path, token=None, body=None, expected=200, verb=None):
        headers = {"apikey": key, "Content-Type": "application/json"}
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
        try:
            for _ in range(2):
                auth = request(
                    "/auth/v1/signup",
                    body={
                        "email": f"eulm-{uuid4().hex}@example.org",
                        "password": secrets.token_urlsafe(32),
                    },
                )
                users.append(auth["user"]["id"])
                if len(users) == 1:
                    first = auth["access_token"]
                else:
                    second = auth["access_token"]
            base = "/rest/v1/"
            req = {"case_id": "2023/0156(COD)"}
            request(base + "monitor_watches", first, req, 201)
            mine = base + "monitor_my_cases?select=case_id"
            if request(mine, first) != [req] or request(mine, second) != []:
                raise AssertionError("User isolation failed")
            request(base + "monitor_watches", second, {**req, "user_id": users[0]}, 403)
            search = base + "rpc/monitor_search"
            query = {
                "p_query": '"customs authorities"',
                "p_case": req["case_id"],
                "p_language": "en",
                "p_limit": 3,
            }
            hits = request(search, second, query)
            if not any(h["page"] and h["url"] for row in hits for h in row["hits"]):
                raise AssertionError("Import a checkpoint with searchable English customs pages first")
            request(search, body=query, expected=(401, 403))
            print(
                "Two Supabase Auth sessions, private watches, public-page RPC and anonymous denial passed."
            )
        finally:
            owner.execute("DELETE FROM auth.users WHERE id=ANY(%s::uuid[])", (users,))


if __name__ == "__main__":
    main()

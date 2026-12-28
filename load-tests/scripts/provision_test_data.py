#!/usr/bin/env python3
"""Provision isolated synthetic EventFlow load-test tenants via the HTTP API.

Stores generated credentials in load-tests/results/test-tenants.json (gitignored,
chmod 0600). Never sends real emails or uses production accounts.
"""

import argparse
import json
import os
import secrets
import sys
import urllib.error
import urllib.request


def http_json(base_url, method, path, body=None, headers=None):
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{base_url.rstrip('/')}{path}", data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, json.loads(raw) if raw else {}


def provision_tenants(base_url, count, output_path):
    tenants = []
    batch = secrets.token_hex(3)
    for idx in range(count):
        username = f"loadtest_{batch}_{idx}"
        password = f"Load!{secrets.token_urlsafe(12)}"
        tenant_name = f"LoadTest Tenant {batch}-{idx}"

        status, _ = http_json(
            base_url,
            "POST",
            "/api/auth/register/",
            {
                "username": username,
                "email": f"{username}@example.test",
                "password": password,
            },
        )
        if status != 201:
            raise RuntimeError(f"Register failed for {username}: HTTP {status}")

        status, tokens = http_json(
            base_url,
            "POST",
            "/api/auth/token/",
            {"username": username, "password": password},
        )
        if status != 200:
            raise RuntimeError(f"Token fetch failed for {username}: HTTP {status}")

        jwt_headers = {"Authorization": f"Bearer {tokens['access']}"}
        status, tenant = http_json(
            base_url,
            "POST",
            "/api/tenants/",
            {"name": tenant_name},
            headers=jwt_headers,
        )
        if status != 201:
            raise RuntimeError(f"Tenant create failed for {tenant_name}: HTTP {status}")

        status, key_resp = http_json(
            base_url,
            "POST",
            f"/api/tenants/{tenant['id']}/api-keys/",
            {"name": f"loadtest-key-{batch}"},
            headers=jwt_headers,
        )
        if status != 201:
            raise RuntimeError(f"API key create failed for {tenant_name}: HTTP {status}")

        tenants.append(
            {
                "name": tenant_name,
                "tenant_id": tenant["id"],
                "username": username,
                "password": password,
                "api_key": key_resp["key"],
            }
        )

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as fh:
        json.dump({"base_url": base_url, "tenants": tenants}, fh, indent=2)
    os.chmod(output_path, 0o600)
    print(f"Provisioned {len(tenants)} isolated load-test tenant(s) -> {output_path} (chmod 0600)")


def main():
    parser = argparse.ArgumentParser(description="Provision isolated EventFlow load-test tenants.")
    parser.add_argument("--host", default="http://127.0.0.1:18080", help="EventFlow base URL.")
    parser.add_argument("--tenants", type=int, default=4, help="Number of isolated tenants (1-20).")
    parser.add_argument(
        "--output",
        default="load-tests/results/test-tenants.json",
        help="Path to write gitignored JSON credentials file.",
    )
    args = parser.parse_args()
    if not (1 <= args.tenants <= 20):
        print("--tenants must be between 1 and 20", file=sys.stderr)
        sys.exit(2)
    provision_tenants(args.host, args.tenants, args.output)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Smoke test for a deployed HR portal (standard library only).

    python scripts/smoke_test.py https://yourname.pythonanywhere.com
    python scripts/smoke_test.py http://127.0.0.1:8000 --allow-http        # local rehearsal
    SMOKE_USERNAME=neha.hr SMOKE_PASSWORD=... python scripts/smoke_test.py https://...   # also log in

Checks the things that usually break on a first deploy: database connection,
HTTPS and security headers, static files, login redirects, the chart API's
permission check and (optionally) a real login. Exit code 0 means every check passed.
"""
import argparse
import http.cookiejar
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

RESULTS = []


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def check(name, ok, detail=""):
    RESULTS.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else ""))


def fetch(opener, url, data=None, headers=None):
    request = urllib.request.Request(url, data=data, headers={"User-Agent": "hr-portal-smoke-test", **(headers or {})})
    try:
        response = opener.open(request, timeout=20)
        return response.status, dict(response.headers), response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:  # 3xx (redirects not followed), 4xx and 5xx
        return error.code, dict(error.headers), error.read().decode("utf-8", "replace")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base_url")
    parser.add_argument("--allow-http", action="store_true", help="skip the HTTPS checks (local rehearsal only)")
    parser.add_argument("--no-redirect-check", action="store_true",
                        help="skip the HTTP-to-HTTPS redirect check (local HTTPS rehearsal on a single port)")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPCookieProcessor(jar))
    print(f"Smoke test: {base}")

    status, headers, body = fetch(opener, base + "/health/")
    health = json.loads(body) if body.startswith("{") else {}
    check("health check answers 200", status == 200, f"HTTP {status}")
    check("database connected", health.get("database") == "ok", str(health.get("database")))

    if not args.allow_http:
        check("served over HTTPS", base.startswith("https://"))
        if not args.no_redirect_check:
            plain = "http://" + base.split("://", 1)[1]
            status_http, headers_http, _ = fetch(opener, plain + "/health/")
            check("plain HTTP redirects to HTTPS", status_http in (301, 302, 307, 308)
                  and headers_http.get("Location", "").startswith("https://"), f"HTTP {status_http}")
        check("HSTS header present", "Strict-Transport-Security" in headers)

    status, headers, body = fetch(opener, base + "/accounts/login/")
    check("login page loads", status == 200, f"HTTP {status}")
    check("clickjacking protection (X-Frame-Options: DENY)", headers.get("X-Frame-Options") == "DENY")
    check("MIME sniffing off (X-Content-Type-Options)", headers.get("X-Content-Type-Options") == "nosniff")
    check("debug pages off", "Traceback" not in body and "DEBUG = True" not in body)
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', body)
    check("login form has a CSRF token", bool(token))

    css = re.search(r'href="([^"]+app[^"]*\.css)"', body)
    if css:
        status_css, headers_css, _ = fetch(opener, urllib.parse.urljoin(base + "/", css.group(1)))
        check("static CSS served (WhiteNoise)", status_css == 200, css.group(1))
        check("static files cached long-term", "max-age" in headers_css.get("Cache-Control", ""))
    else:
        check("static CSS linked from the login page", False)

    status, headers, _ = fetch(opener, base + "/dashboard/")
    check("pages need login", status == 302 and "/accounts/login/" in headers.get("Location", ""), f"HTTP {status}")
    status, _, _ = fetch(opener, base + "/api/dashboard/payroll-trend/")
    check("chart API refuses anonymous users", status == 403, f"HTTP {status}")
    status, _, body = fetch(opener, base + "/no-such-page-for-smoke-test/")
    check("custom 404 page", status == 404 and "Traceback" not in body, f"HTTP {status}")

    username, password = os.environ.get("SMOKE_USERNAME"), os.environ.get("SMOKE_PASSWORD")
    if username and password and token:
        form = urllib.parse.urlencode({"csrfmiddlewaretoken": token.group(1), "username": username,
                                       "password": password}).encode()
        status, headers, _ = fetch(opener, base + "/accounts/login/", data=form,
                                   headers={"Referer": base + "/accounts/login/",
                                            "Content-Type": "application/x-www-form-urlencoded"})
        check("login works", status == 302 and "/accounts/login/" not in headers.get("Location", ""), f"HTTP {status}")
        status, _, body = fetch(opener, base + "/dashboard/")
        check("dashboard opens after login", status in (200, 302), f"HTTP {status}")
    else:
        print("  [SKIP] login (set SMOKE_USERNAME and SMOKE_PASSWORD to include it)")

    passed = sum(RESULTS)
    print(f"{passed}/{len(RESULTS)} checks passed.")
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Diagnostic check for yt-dlp JS runtime + PO-token pipeline."""

import importlib
import shutil
import subprocess
import sys
import urllib.request


def check(name, fn):
    try:
        fn()
        print(f"[OK]   {name}")
        return True
    except Exception as e:
        print(f"[FAIL] {name}: {e}")
        return False


def js_runtime():
    if not shutil.which("deno"):
        raise RuntimeError("deno binary not found on PATH")

    out = subprocess.run(
        ["deno", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )

    if "deno" not in out.stdout.lower():
        raise RuntimeError(
            f"unexpected deno --version output: {out.stdout}"
        )


def ejs_solver():
    importlib.import_module("yt_dlp_ejs")


def bgutil_plugin():
    import importlib.metadata
    try:
        importlib.metadata.version('bgutil-ytdlp-pot-provider')
    except importlib.metadata.PackageNotFoundError:
        raise RuntimeError("bgutil-ytdlp-pot-provider package not found in pip metadata")


def pot_provider_reachable():
    with urllib.request.urlopen(
        "http://pot_provider:4416/ping",
        timeout=5,
    ) as r:
        if r.status != 200:
            raise RuntimeError(
                f"unexpected status {r.status}"
            )


def simulate_extraction():
    import tempfile
    import os
    cookie_path = os.environ.get("YOUTUBE_COOKIES_FILE", "/app/youtube_cookies.txt")
    if not os.path.exists(cookie_path):
        raise RuntimeError(f"Cookie file not found at {cookie_path}. Authentication requires cookies.")

    with tempfile.NamedTemporaryFile(mode='w+', delete=False) as tmp_cookie:
        with open(cookie_path, 'r') as src_cookie:
            tmp_cookie.write(src_cookie.read())
        tmp_cookie_path = tmp_cookie.name

    try:
        out = subprocess.run(
            [
                "yt-dlp",
                "--simulate",
                "--skip-download",
                "--print",
                "%(id)s | %(title)s",
                "--cookies",
                tmp_cookie_path,
                "--extractor-args",
                "youtubepot-bgutilhttp:base_url=http://pot_provider:4416",
                "https://www.youtube.com/watch?v=eRsGyueVLvQ",
            ],
            capture_output=True,
            text=True,
        )
        if out.returncode != 0:
            raise RuntimeError(f"yt-dlp simulation failed: {out.stderr}")
    finally:
        if os.path.exists(tmp_cookie_path):
            os.remove(tmp_cookie_path)


if __name__ == "__main__":
    results = [
        check(
            "JS runtime (deno) present",
            js_runtime,
        ),
        check(
            "EJS challenge solver importable",
            ejs_solver,
        ),
        check(
            "bgutil PO-token plugin installed",
            bgutil_plugin,
        ),
        check(
            "worker can reach pot_provider:4416",
            pot_provider_reachable,
        ),
        check(
            "yt-dlp extraction simulation succeeds",
            simulate_extraction,
        ),
    ]

    sys.exit(0 if all(results) else 1)

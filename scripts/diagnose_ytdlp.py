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
    out = subprocess.run(
        ["yt-dlp", "--list-extractor-args", "youtube"],
        capture_output=True,
        text=True,
    )

    out2 = subprocess.run(
        [
            "yt-dlp",
            "--verbose",
            "--simulate",
            "--skip-download",
            "--print",
            "id",
            "about:blank",
        ],
        capture_output=True,
        text=True,
    )

    combined = (
        out.stdout
        + out.stderr
        + out2.stdout
        + out2.stderr
    )

    if "bgutil" not in combined.lower():
        raise RuntimeError(
            "bgutil PO-token plugin not detected in yt-dlp plugin discovery"
        )


def pot_provider_reachable():
    with urllib.request.urlopen(
        "http://pot_provider:4416/ping",
        timeout=5,
    ) as r:
        if r.status != 200:
            raise RuntimeError(
                f"unexpected status {r.status}"
            )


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
            "bgutil PO-token plugin available",
            bgutil_plugin,
        ),
        check(
            "worker can reach pot_provider:4416",
            pot_provider_reachable,
        ),
    ]

    sys.exit(0 if all(results) else 1)

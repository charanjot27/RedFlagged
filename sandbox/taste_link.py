#!/usr/bin/env python3
"""Open one suspicious link in a throwaway phone browser, feed it fake details, and watch.

    python taste_link.py --task task.json --out OUTDIR

Writes OUTDIR/report.json (raw observations, never a verdict) and OUTDIR/video.mp4
(or video.webm when ffmpeg is missing). Self-contained on purpose: the sandbox image does not
carry the Red Flagged package, and nothing here holds a real key or a real personal detail.

Safety:
* every request (including each redirect hop) is resolved and refused unless all of its
  addresses are public; in production the browser also goes through proxy/logging_proxy.py,
  which connects to the address it checked (no DNS rebinding);
* request count, response size and total time are capped;
* bait is generated fresh for each run and is never a real person's detail.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import string
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, quote_plus, urljoin, urlsplit

MAX_REQUESTS = 400
MAX_REDIRECTS = 8
MAX_LOGGED_REQUESTS = 150
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_POST_EXCERPT = 300
MAX_TEXT = 2000
NAV_TIMEOUT_MS = 20_000
SETTLE_SECONDS = 2.5
VIDEO_SIZE = {"width": 412, "height": 839}

# --- addresses -------------------------------------------------------------------------------


def is_public_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address):
        mapped = addr.ipv4_mapped or addr.sixtofour
        if mapped is not None:
            return is_public_ip(str(mapped))
        if addr.teredo is not None:
            return False
    return bool(addr.is_global) and not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def host_problem(host: str, allow_private: set[str]) -> str | None:
    """None if the host may be contacted, else the reason it may not."""
    host = host.strip("[]").lower()
    if not host:
        return "missing host"
    if host in allow_private:
        return None
    try:
        infos = socket.getaddrinfo(host, None, 0, socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        return f"cannot resolve: {exc}"
    ips = {str(info[4][0]) for info in infos}
    bad = sorted(ip for ip in ips if not is_public_ip(ip))
    return f"non-public address {', '.join(bad)}" if bad or not ips else None


# --- bait --------------------------------------------------------------------------------------

_VERHOEFF_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_VERHOEFF_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def verhoeff_valid(number: str) -> bool:
    c = 0
    for i, digit in enumerate(reversed(number)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(digit)]]
    return c == 0


def _digits(n: int) -> str:
    return "".join(secrets.choice(string.digits) for _ in range(n))


def _luhn_complete(prefix_and_body: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(prefix_and_body)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return prefix_and_body + str((10 - total % 10) % 10)


def make_bait() -> dict[str, str]:
    """Fresh fake details. None of these can belong to a real person or card."""
    aadhaar = secrets.choice("23456789") + _digits(11)
    if verhoeff_valid(aadhaar):  # a real Aadhaar always passes Verhoeff; ours must not
        aadhaar = aadhaar[:-1] + str((int(aadhaar[-1]) + 1) % 10)
    tag = secrets.token_hex(3)
    return {
        "otp": _digits(6),
        "pin": _digits(4),
        "upi_pin": _digits(6),
        "password": f"Rf{secrets.token_urlsafe(9)}!",
        # 400000 is a payment-network test range: never a real card.
        "card": _luhn_complete("400000" + _digits(9)),
        "cvv": _digits(3),
        "expiry": "12/30",
        # Indian mobile numbers start with 6-9; a 5 is never a real person's phone.
        "phone": "5" + _digits(9),
        "email": f"rf.{tag}@example.com",
        "name": "Asha Verma",
        "aadhaar": aadhaar,
        "pan": f"RFX{secrets.choice('PCHAT')}{secrets.choice(string.ascii_uppercase)}{_digits(4)}Z",
        "account": "00" + _digits(10),
        "dob": "01/01/1970",
        "amount": "1",
        "text": f"rf{tag}",
    }


# Distinctive values we look for in outgoing traffic. Short PINs and CVVs are left out: a 3-4
# digit number turns up in ordinary traffic by chance, and a false "proof" is worse than none.
_LEAK_FIELDS = ("otp", "upi_pin", "password", "card", "aadhaar", "phone", "email", "pan", "account")


def leak_patterns(value: str) -> list[re.Pattern[str]]:
    """Ways a page may send a value: as typed, without spaces, URL-encoded, or base64."""
    compact = re.sub(r"[\s-]", "", value)
    forms = {
        value,
        compact,
        quote(value, safe=""),
        quote_plus(value),
        base64.b64encode(value.encode()).decode(),
    }
    if len(compact) >= 8 and compact.isdigit():
        forms.add(" ".join(compact[i : i + 4] for i in range(0, len(compact), 4)))
        forms.add(quote_plus(" ".join(compact[i : i + 4] for i in range(0, len(compact), 4))))
    patterns = []
    for form in forms:
        escaped = re.escape(form)
        # Digits must stand alone: "482913" inside a timestamp is not a leak.
        patterns.append(re.compile(rf"(?<![0-9]){escaped}(?![0-9])" if form[:1].isdigit() else escaped))
    return patterns


# --- field recognition --------------------------------------------------------------------------

FIELD_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("upi_pin", re.compile(r"upi.?pin|mpin|यूपीआई.?पिन", re.I)),
    (
        "otp",
        re.compile(r"\botp\b|one.?time|verification.?code|\bcode\b|ओटीपी|ओ\.टी\.पी|ਓਟੀਪੀ|sms.?code", re.I),
    ),
    ("cvv", re.compile(r"cvv|cvc|security.?code|csc", re.I)),
    ("expiry", re.compile(r"expir|exp.?date|valid.?thru|mm.?yy|cc-exp", re.I)),
    ("card", re.compile(r"card.?(no|num)|cc-number|debit|credit|card\b|कार्ड", re.I)),
    ("pin", re.compile(r"\bpin\b|atm.?pin|पिन|ਪਿੰਨ", re.I)),
    ("password", re.compile(r"pass(word|wd)?|पासवर्ड|ਪਾਸਵਰਡ", re.I)),
    ("aadhaar", re.compile(r"aadh?aa?r|uidai|आधार|ਆਧਾਰ", re.I)),
    ("pan", re.compile(r"\bpan\b|pan.?card|पैन", re.I)),
    ("account", re.compile(r"account|a/c|खाता|ਖਾਤਾ", re.I)),
    ("phone", re.compile(r"phone|mobile|\btel\b|whatsapp|मोबाइल|फ़ोन|फोन|ਮੋਬਾਈਲ", re.I)),
    ("email", re.compile(r"e-?mail|ईमेल", re.I)),
    ("dob", re.compile(r"\bdob\b|birth|जन्म", re.I)),
    ("amount", re.compile(r"amount|राशि|₹", re.I)),
    ("name", re.compile(r"name|नाम|ਨਾਮ", re.I)),
]
_TYPE_HINTS = {"password": "password", "email": "email", "tel": "phone"}

SUBMIT_RE = re.compile(
    r"submit|continue|verify|log.?in|sign.?in|next|proceed|confirm|pay|claim|update|get|send|redeem|"
    r"जमा|सबमिट|आगे|सत्यापित|लॉग|भुगतान|ਜਮ੍ਹਾਂ|ਅੱਗੇ",
    re.I,
)

_MARK_INPUTS_JS = """
(start) => {
  const out = [];
  let i = start;
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const s = window.getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const labelOf = (el) => {
    let t = '';
    if (el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l) t += l.innerText;
    }
    const p = el.closest('label');
    if (p) t += ' ' + p.innerText;
    const prev = el.previousElementSibling;
    if (prev && prev.innerText) t += ' ' + prev.innerText.slice(0, 80);
    return t.slice(0, 200);
  };
  for (const el of document.querySelectorAll('input, textarea, select')) {
    if (el.dataset.rfIdx || el.disabled || el.readOnly || !visible(el)) continue;
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    const skip = ['hidden', 'submit', 'button', 'image', 'reset', 'file', 'radio', 'range', 'color'];
    if (skip.includes(type)) continue;
    el.dataset.rfIdx = String(i);
    out.push({idx: i, tag: el.tagName.toLowerCase(), type,
      text: [el.name, el.id, el.placeholder, el.getAttribute('autocomplete'), el.getAttribute('aria-label'),
             labelOf(el)].filter(Boolean).join(' ').slice(0, 300),
      maxlength: el.maxLength > 0 ? el.maxLength : null});
    i++;
  }
  return out;
}
"""


def classify(descriptor: dict[str, Any]) -> str:
    kind = _TYPE_HINTS.get(str(descriptor.get("type")))
    text = str(descriptor.get("text") or "")
    for name, pattern in FIELD_PATTERNS:
        if pattern.search(text):
            if kind == "password" and name not in ("pin", "upi_pin", "otp", "cvv", "aadhaar"):
                return "password"
            return name
    if kind:
        return kind
    if descriptor.get("type") == "checkbox":
        return "checkbox"
    if descriptor.get("tag") == "select":
        return "select"
    return "text"


def value_for(kind: str, bait: dict[str, str], maxlength: int | None) -> str:
    value = bait.get(kind, bait["text"])
    if maxlength and len(value) > maxlength:
        value = re.sub(r"\s", "", value)[:maxlength]
    return value


_REDIRECT_PAGE = "<!doctype html><meta charset=utf-8><script>location.replace({url})</script>"


class _Blocked(Exception):
    def __init__(self, host: str, url: str, reason: str) -> None:
        super().__init__(reason)
        self.host, self.url, self.reason = host, url, reason


# --- the run ----------------------------------------------------------------------------------


class Run:
    def __init__(self, task: dict[str, Any], out: Path) -> None:
        inputs = task.get("inputs") or {}
        self.url = str(inputs["url"])
        self.use_bait = bool(inputs.get("bait", True))
        self.max_steps = max(1, min(int(inputs.get("max_steps", 3)), 3))
        self.allow_private = {str(h).lower() for h in inputs.get("allow_private_hosts") or []}
        self.timeout = max(10, int(task.get("timeout_seconds") or 90))
        self.out = out
        self.started = time.monotonic()
        self.bait = make_bait()
        self.leak_patterns = {f: leak_patterns(self.bait[f]) for f in _LEAK_FIELDS}
        self.bait_live = False  # set once we start typing: earlier requests cannot hold bait
        self.lock = threading.Lock()
        self.request_count = 0
        self.leak_seen: set[tuple[str, str]] = set()
        self.report: dict[str, Any] = {
            "schema": "link-report/1",
            "url": self.url,
            "final_url": "",
            "title": "",
            "text_excerpt": "",
            "forms": [],
            "requests": [],
            "bait_leaks": [],
            "blocked_requests": [],
            "steps": 0,
            "bait_used": self.use_bait,
            "error": None,
            "duration_ms": 0,
        }

    def remaining(self) -> float:
        return self.timeout - (time.monotonic() - self.started)

    # -- network ---------------------------------------------------------------------------

    def handle_route(self, route: Any) -> None:
        request = route.request
        url = request.url
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        with self.lock:
            self.request_count += 1
            over = self.request_count > MAX_REQUESTS
        if parts.scheme not in ("http", "https") or over:
            self._block(host, url, "request limit reached" if over else f"scheme {parts.scheme}")
            route.abort("blockedbyclient")
            return
        problem = host_problem(host, self.allow_private)
        if problem:
            self._block(host, url, problem)
            route.abort("blockedbyclient")
            return
        post = request.post_data or ""
        self._log(request.method, host, url, post)
        self._find_leaks(host, url, post)
        try:
            response, final_url = self._fetch_checked(route, url, request.is_navigation_request())
        except _Blocked as exc:
            route.abort("blockedbyclient")
            self._block(exc.host, exc.url, exc.reason)
            return
        except Exception as exc:  # network error on the hostile side
            self._block(host, url, f"fetch failed: {type(exc).__name__}")
            route.abort("failed")
            return
        if response is None:
            # A navigation redirect. The browser does not route the hop it follows by itself, so
            # we send it there with a fresh navigation, which comes back through this handler.
            route.fulfill(
                status=200, content_type="text/html", body=_REDIRECT_PAGE.format(url=json.dumps(final_url))
            )
            return
        body = response.body()
        if len(body) > MAX_RESPONSE_BYTES:
            self._block(host, url, "response too large")
            route.abort("blockedbyclient")
            return
        route.fulfill(response=response, body=body)

    def _fetch_checked(self, route: Any, url: str, navigation: bool) -> tuple[Any, str]:
        """Fetch without following redirects; check every hop's host before it is contacted."""
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            timeout = min(NAV_TIMEOUT_MS, max(1000, int(self.remaining() * 1000)))
            response = route.fetch(url=current, max_redirects=0, timeout=timeout)
            location = response.headers.get("location")
            if not (300 <= response.status < 400 and location):
                return response, current
            nxt = urljoin(current, location)
            parts = urlsplit(nxt)
            host = (parts.hostname or "").lower()
            self._log("REDIRECT", host, nxt, "")
            problem = (
                f"scheme {parts.scheme}"
                if parts.scheme not in ("http", "https")
                else host_problem(host, self.allow_private)
            )
            if problem:
                raise _Blocked(host, nxt, f"redirect to {problem}")
            if navigation:
                return None, nxt
            current = nxt
        raise _Blocked(urlsplit(current).hostname or "", current, "too many redirects")

    def _block(self, host: str, url: str, reason: str) -> None:
        with self.lock:
            if len(self.report["blocked_requests"]) < 50:
                self.report["blocked_requests"].append(
                    {"host": host, "url": url[:300], "reason": reason[:200]}
                )

    def _log(self, method: str, host: str, url: str, post: str) -> None:
        with self.lock:
            if len(self.report["requests"]) < MAX_LOGGED_REQUESTS:
                self.report["requests"].append(
                    {"method": method, "host": host, "url": url[:500], "post": post[:MAX_POST_EXCERPT]}
                )

    def _find_leaks(self, host: str, url: str, post: str) -> None:
        if not (self.use_bait and self.bait_live):
            return
        haystack = f"{url}\n{post}"
        for field, patterns in self.leak_patterns.items():
            if any(p.search(haystack) for p in patterns):
                key = (field, host)
                with self.lock:
                    if key not in self.leak_seen:
                        self.leak_seen.add(key)
                        self.report["bait_leaks"].append({"field": field, "host": host, "url": url[:300]})

    # -- page --------------------------------------------------------------------------------

    def fill_step(self, page: Any, step: int, start_idx: int) -> int:
        descriptors = page.evaluate(_MARK_INPUTS_JS, start_idx)
        if not descriptors:
            return 0
        kinds = []
        last = None
        for d in descriptors:
            kind = classify(d)
            kinds.append(kind)
            locator = page.locator(f'[data-rf-idx="{d["idx"]}"]').first
            try:
                if kind == "checkbox":
                    locator.check(timeout=2000)
                elif kind == "select":
                    options = locator.locator("option").all()
                    if len(options) > 1:
                        locator.select_option(index=1, timeout=2000)
                elif self.use_bait:
                    self.bait_live = True
                    locator.fill(value_for(kind, self.bait, d.get("maxlength")), timeout=3000)
                    last = locator
            except Exception:  # noqa: S112 (field moved or vanished: keep going with the others)
                continue
        self.report["forms"].append(
            {"step": step, "fields": [k for k in kinds if k not in ("checkbox", "select")]}
        )
        if self.use_bait:
            self.submit(page, last)
        return len(descriptors)

    def submit(self, page: Any, last: Any) -> None:
        candidates = page.locator("button, input[type=submit], input[type=button], a[role=button], [onclick]")
        for i in range(min(candidates.count(), 30)):
            el = candidates.nth(i)
            try:
                if not el.is_visible():
                    continue
                label = (
                    (el.inner_text(timeout=500) or "") + " " + (el.get_attribute("value", timeout=500) or "")
                )
                if SUBMIT_RE.search(label) or el.get_attribute("type", timeout=500) == "submit":
                    el.click(timeout=3000, no_wait_after=True)
                    return
            except Exception:  # noqa: S112 (button detached while we looked: try the next one)
                continue
        if last is not None:
            with contextlib.suppress(Exception):
                last.press("Enter", timeout=2000)

    def settle(self, page: Any) -> None:
        idle_ms = int(min(6, max(1, self.remaining() - 5)) * 1000)
        with contextlib.suppress(Exception):  # busy pages never go idle; we wait a fixed time below
            page.wait_for_load_state("networkidle", timeout=idle_ms)
        page.wait_for_timeout(int(SETTLE_SECONDS * 1000))

    def observe(self, page: Any) -> None:
        try:
            if page.url.startswith(("http://", "https://")):
                self.report["final_url"] = page.url
            self.report["title"] = (page.title() or "")[:300]
            self.report["text_excerpt"] = (page.inner_text("body", timeout=3000) or "")[:MAX_TEXT]
        except Exception as exc:
            self.report["error"] = self.report["error"] or f"could not read page: {type(exc).__name__}"

    def execute(self) -> None:
        from playwright.sync_api import sync_playwright

        raw_video = self.out / "raw-video"
        with sync_playwright() as p:
            launch: dict[str, Any] = {
                "headless": True,
                "args": ["--disable-features=WebRtcHideLocalIpsWithMdns"],
            }
            if os.environ.get("PLAYWRIGHT_CHROMIUM_PATH"):
                launch["executable_path"] = os.environ["PLAYWRIGHT_CHROMIUM_PATH"]
            if os.environ.get("RF_PROXY"):
                launch["proxy"] = {"server": os.environ["RF_PROXY"]}
            browser = p.chromium.launch(**launch)
            device = dict(p.devices["Pixel 7"])
            device.pop("default_browser_type", None)
            context = browser.new_context(
                **device,
                locale="en-IN",
                timezone_id="Asia/Kolkata",
                record_video_dir=str(raw_video),
                record_video_size=VIDEO_SIZE,
                accept_downloads=False,
                service_workers="block",
                permissions=[],
            )
            context.set_default_timeout(NAV_TIMEOUT_MS)
            context.route("**/*", self.handle_route)
            page = context.new_page()
            page.on("dialog", lambda d: d.dismiss())
            video = page.video
            try:
                page.goto(self.url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
                self.settle(page)
                self.observe(page)
                next_idx = 0
                for step in range(1, self.max_steps + 1):
                    if self.remaining() < 15:
                        break
                    count = self.fill_step(page, step, next_idx)
                    if not count:
                        break
                    next_idx += count
                    self.report["steps"] = step
                    if not self.use_bait:
                        break
                    self.settle(page)
                    self.observe(page)
            except Exception as exc:
                self.report["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                self.observe(page)
            finally:
                context.close()  # writes the video
                browser.close()
            if video is not None:
                try:
                    self.save_video(Path(video.path()))
                except Exception as exc:
                    self.report["video_error"] = f"{type(exc).__name__}: {exc}"[:300]
        shutil.rmtree(raw_video, ignore_errors=True)

    def save_video(self, webm: Path) -> None:
        if not webm.exists():
            return
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            mp4 = self.out / "video.mp4"
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "error",
                    "-i",
                    str(webm),
                    "-movflags",
                    "+faststart",
                    "-pix_fmt",
                    "yuv420p",
                    "-vf",
                    "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                    str(mp4),
                ],
                check=True,
                timeout=60,
                stdin=subprocess.DEVNULL,
            )
            self.report["video"] = mp4.name
        else:
            target = self.out / "video.webm"
            shutil.move(str(webm), target)
            self.report["video"] = target.name

    def write(self) -> None:
        with self.lock:
            self.report["duration_ms"] = int((time.monotonic() - self.started) * 1000)
            data = json.dumps(self.report, ensure_ascii=False, indent=1)
        tmp = self.out / "report.json.tmp"
        tmp.write_text(data, encoding="utf-8")
        tmp.replace(self.out / "report.json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--task", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    run = Run(json.loads(args.task.read_text(encoding="utf-8")), args.out)

    def watchdog() -> None:
        # Hard stop: keep what we saw so far (it may already hold proof), then exit.
        run.report["error"] = "time limit reached"
        run.write()
        os._exit(3)

    timer = threading.Timer(run.timeout, watchdog)
    timer.daemon = True
    timer.start()
    try:
        run.execute()
    except Exception as exc:
        run.report["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
    finally:
        timer.cancel()
    run.write()
    return 0


if __name__ == "__main__":
    sys.exit(main())

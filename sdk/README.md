# Red Flagged Shield

**Add one line, see what your app is about to leak.**

Shield watches every request your program sends. If a secret or someone's personal data is about to
leave (an AWS key, a card number, an Aadhaar or PAN number, a password, an OTP), it tells you, or stops
the request before a single byte is sent.

* Python and Node.js, no dependencies.
* Works with the libraries you already use: `requests`, `urllib`, `http.client`, `httpx`, `aiohttp`
  (Python); `http`, `https`, `fetch` (Node.js).
* **Your data stays on your machine.** Requests are checked inside your own program. Nothing you send
  is ever uploaded to Red Flagged.
* Plus an **MCP server**, so AI agents and assistants (any MCP client) check links, messages and
  files with Red Flagged before they open or install anything.

## Python

```bash
pip install redflagged-shield
```

```python
import redflagged_shield

redflagged_shield.protect()  # warn
```

When your app sends a PAN number to another company's server, you see:

```
🚩 Red Flagged Shield: PAN number (ABCP…4F) in body → api.partner.com [sent (warn mode)]
```

Only a short preview is ever shown; the full value is never printed or logged.

**Stop leaks instead of warning:**

```python
redflagged_shield.protect(mode="block")  # raises redflagged_shield.DataLeakBlocked
```

**Only around one piece of code:**

```python
from redflagged_shield import protected

with protected(mode="block"):
    send_report()


@protected(mode="block")
def sync_customers(): ...
```

### No code changes at all

```bash
# one program
redflagged-shield run -- python app.py
redflagged-shield run --block -- python app.py

# or every Python program in this terminal (the package installs a tiny start-up hook that does
# nothing unless this variable is set)
export REDFLAGGED_SHIELD=warn        # or block, or log
python app.py
```

Other settings: `REDFLAGGED_SHIELD_ALLOW=api.mycompany.com,payments.example.com` and
`REDFLAGGED_SHIELD_DESTINATIONS=1` (see "Check where data goes" below).

### Other commands

```bash
redflagged-shield scan .        # find secrets and personal data in your files (exit code 1 if serious)
redflagged-shield doctor        # what Shield watches on this machine, is the server reachable
```

## Node.js

```bash
npm install @redflagged/shield
```

```js
require("@redflagged/shield").protect();                  // warn
require("@redflagged/shield").protect({ mode: "block" }); // throws / rejects with DataLeakBlocked
```

```js
import { protect } from "@redflagged/shield";
const shield = protect({ mode: "block", allowHosts: ["api.mycompany.com"] });
// ...
shield.stop();
```

No code changes:

```bash
REDFLAGGED_SHIELD=block node -r @redflagged/shield/register app.js
export NODE_OPTIONS="-r @redflagged/shield/register"   # every Node program in this terminal
```

## Warn, block or log

| Mode | What happens |
|---|---|
| `warn` (default) | The request is sent; one clear line is printed to stderr and logged. |
| `block` | The request is **not** sent. Python raises `DataLeakBlocked`; Node.js throws, rejects, or fails the request with it. |
| `log` | Nothing printed; only the `on_event` / `onEvent` callback and the `redflagged_shield` logger. |

Every event (`on_event=` in Python, `onEvent:` in Node.js) has the host, method, the address without its
query string, and the findings with their kind, severity, where they were (url, header, body) and a
short preview.

## What it looks for

| Severity | What |
|---|---|
| High | AWS, Google Cloud and Azure keys · GitHub, GitLab, Slack, Stripe (live), OpenAI and Anthropic keys · private keys · card numbers (Luhn-checked) and CVVs · Aadhaar (Verhoeff-checked) · PAN |
| Medium | passwords in forms and JSON · OTP / PIN / MPIN fields · login tokens (JWT) outside sign-in headers · Indian mobile numbers · UPI ids · Stripe test keys |
| Low (off by default; `min_severity="low"`) | email addresses · IFSC codes |

**Not flagged, because it is normal:**

* Anything sent to your own computer (`localhost`, `127.x`).
* Hosts you allow: `allow_hosts=["api.mycompany.com"]` (a name also covers its sub-domains).
* **A secret going to the service that issued it**: an AWS key to `*.amazonaws.com`, a GitHub token to
  `github.com`, a Stripe key to `stripe.com`, an OpenAI key to `openai.com`, and so on.
* Login tokens in `Authorization` or `Cookie` headers (that is how apps sign in).
* Timestamps, order ids, UUIDs and amounts: numbers must pass the real checksum to count.

## Check where data goes (optional)

```python
redflagged_shield.protect(check_destinations=True)  # Python
protect({checkDestinations: true}) // Node.js
```

The first time your app talks to a new host, Shield asks Red Flagged (in the background, once per host)
whether that destination is dangerous. **Only the address's origin is sent** (for example
`https://api.partner.com/`), never the request itself. If Red Flagged answers Danger, you are warned,
and in block mode later requests to that host are stopped. If Red Flagged cannot be reached, nothing is
blocked (you see one notice).

The server is `http://127.0.0.1:8080` (run `redflagged serve`) unless you set `REDFLAGGED_SERVER`.
A device key is created once and kept in `~/.redflagged/shield.json`, readable only by you.

## Protect your AI agent (MCP)

AI coding agents open links, install packages and copy text around. Give them Red Flagged:

Add it to any MCP client (AI coding agents, desktop assistants, IDEs). The command is
`redflagged-shield mcp`; most clients take a config like this:

```json
{
  "mcpServers": {
    "redflagged": { "command": "redflagged-shield", "args": ["mcp"] }
  }
}
```

Tools the agent gets:

| Tool | What it does |
|---|---|
| `check_link` | Opens the link in Red Flagged's throwaway browser and returns Danger / Not sure / Nothing bad found. Agents are told to call it before visiting or installing from a link. |
| `check_message` | Checks a message for scams (OTP requests, fake KYC, prize and job scams, false news). |
| `scan_for_secrets` | Finds secrets and personal data in text, **locally**, without sending anything. |
| `check_file` | Checks an app, photo, video or a zipped tool / MCP server / skill (≤ 20 MB) before it is installed. |

To also stop an agent's own scripts from leaking keys, run the agent's commands with
`REDFLAGGED_SHIELD=block` set.

## Limits (honest)

* Shield sees requests made through the libraries listed above. Programs that talk to the network from
  C code (for example gRPC, database drivers, `pycurl`) are not inspected; raw sockets are only checked
  for their destination.
* Bodies sent as files or streams are not read (reading them would change what your app sends). The
  first 1 MB of a body is checked.
* A determined program can switch Shield off; it protects against mistakes and careless code, not
  against code written to evade it.
* Detection is pattern-based. It can miss a secret in an unusual format, and a rare false alarm can
  happen: use `allow_hosts` for hosts that should receive personal data (for example your own sign-in
  server).

## Develop

```bash
cd sdk/python && pip install -e ".[test]" && pytest -q
cd sdk/js && npm test
```

Both packages share their detection test cases in `sdk/test-vectors.json`.

# Red Flagged secret guard

Let an AI coding agent work on your project **without ever seeing a real secret**.

1. `scan` finds secrets (built-in rules, plus [Gitleaks](https://github.com/gitleaks/gitleaks) when installed).
2. `prepare` makes a copy of the project in which every secret is swapped for a fake of the same shape.
   The map from fake to real is kept in `~/.redflagged/guard/<session>/map.json` (mode 0600), outside the copy.
3. `run` starts the agent in Docker. It can only see the copy, and it can only reach websites your policy allows,
   through an allow-list proxy.
4. `review` shows a diff and warns if the agent copied a secret somewhere new or deleted tests.
5. `apply` copies the changes back and puts real secrets back **only in the files they came from**.

Nothing is uploaded to Red Flagged or anyone else.

## Install

Requires Python 3.12+ and, for `run`, Docker.

| System | Steps |
| --- | --- |
| macOS | `brew install pipx docker` (or Docker Desktop), then `pipx install "redflagged[guard]"` |
| Linux | Install Docker Engine, then `pipx install "redflagged[guard]"` |
| Windows | Install Docker Desktop (WSL 2 backend) and Python, then `py -m pip install --user pipx` and `pipx install "redflagged[guard]"` |

From a checkout: `pipx install ".[guard]"`. Optional: install Gitleaks for extra secret rules.

Build the proxy image once, from the repository root:

```bash
docker build -f guard/Dockerfile.proxy -t redflagged-guard-proxy .
```

## Use

```bash
redflagged-guard scan ~/code/shop
redflagged-guard prepare ~/code/shop --out ~/agent-copies/shop --policy guard/examples/policy.json
redflagged-guard run --session <id> --policy guard/examples/policy.json --env ANTHROPIC_API_KEY -- npx -y @anthropic-ai/claude-code
redflagged-guard review --session <id>
redflagged-guard apply --session <id>
```

`--env NAME` passes one variable from your shell (for example the agent's own API key) into the container
without printing it. Add `--dry-run` to `run` to see the exact Docker commands.

## Policies

Cedar (`.cedar`, needs `cedarpy`, included in the `guard` extra), see `examples/policy.cedar`:

* `Action::"connect"` on `Host::"<name>"`: websites the agent may reach.
* `Action::"read"` on `File::"<path relative to the project>"`: files copied into the workspace.

Anything not permitted is denied.

Built-in JSON (`.json`), see `examples/policy.json`:

```json
{"allow_hosts": ["api.anthropic.com", "*.npmjs.org"], "deny_paths": [".env*", "**/*.pem"], "allow_paths": []}
```

Without a policy, `prepare` copies every file and no website is allowed.

## Limits

* A secret our rules (and Gitleaks) do not recognise stays real in the copy. Run `scan` first and check its list.
* Files larger than 5 MB and binary files are copied unchanged and not scanned.
* The container is a strong boundary, not a perfect one. Keep Docker up to date.

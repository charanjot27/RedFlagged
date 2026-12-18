import json
import stat

import pytest

from redflagged.guard import cli
from redflagged.guard.detect import make_fake, scan_text
from redflagged.guard.policy import JsonPolicy, PolicyError, load_policy
from redflagged.guard.session import GuardError, Session, apply, prepare, review

# Built at runtime so this file never contains a real-looking secret.
AWS_ID = "AKIA" + "QX7RZ3TEST5ABCDE"
STRIPE = "sk_" + "live_" + "a1B2c3D4e5F6g7H8i9J0k1L2"
DB_PASSWORD = "Xk9-q2Lm7_vB4zR8"  # gitleaks:allow (made-up test value)


@pytest.fixture(autouse=True)
def guard_home(tmp_path, monkeypatch):
    monkeypatch.setenv("REDFLAGGED_GUARD_HOME", str(tmp_path / "guardhome"))


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text(f"token={STRIPE}\n")
    (root / ".env").write_text(f"AWS_ACCESS_KEY_ID={AWS_ID}\nDB_PASSWORD={DB_PASSWORD}\nDEBUG=true\n")
    (root / "src" / "pay.py").write_text(f'STRIPE_KEY = "{STRIPE}"\n\ndef pay():\n    return 1\n')
    (root / "tests" / "test_pay.py").write_text("def test_pay():\n    assert True\n")
    (root / "README.md").write_text("Shop\n")
    return root


def test_scan_finds_secrets_and_never_prints_them(project, capsys):
    assert cli.main(["scan", str(project), "--json"]) == 1
    out = capsys.readouterr().out
    rules = {f["rule"] for f in json.loads(out)}
    assert {"aws_access_key", "stripe_key", "generic_secret"} <= rules
    assert AWS_ID not in out and STRIPE not in out and DB_PASSWORD not in out
    assert not any(f["path"].startswith(".git/") for f in json.loads(out))


def test_placeholders_are_not_secrets():
    assert not scan_text(".env", "API_KEY=your_api_key_here\nPASSWORD=changeme123\n")


def test_fakes_keep_shape():
    fake = make_fake(STRIPE, set())
    assert fake != STRIPE and len(fake) == len(STRIPE) and fake.startswith("sk_live_")
    fake_id = make_fake(AWS_ID, set())
    assert fake_id.startswith("AKIA") and len(fake_id) == 20


def test_round_trip(project, tmp_path):
    copy = tmp_path / "copy"
    session = prepare(project, copy)

    # The copy holds no real secret, and the map is private and outside the copy.
    for path in copy.rglob("*"):
        if path.is_file():
            text = path.read_text()
            assert AWS_ID not in text and STRIPE not in text and DB_PASSWORD not in text
    assert not (copy / ".git").exists()
    map_file = session.directory / "map.json"
    assert stat.S_IMODE(map_file.stat().st_mode) == 0o600
    assert copy not in map_file.parents

    # The agent edits code, adds a file and copies the fake key into a log.
    fake_stripe = session.secret_map()[STRIPE]
    pay = copy / "src" / "pay.py"
    pay.write_text(pay.read_text().replace("return 1", "return 2"))
    (copy / "src" / "new.py").write_text("X = 1\n")
    (copy / "debug.log").write_text(f"using {fake_stripe}\n")
    (copy / "tests" / "test_pay.py").unlink()

    plan = review(Session.load(session.session_id))
    assert plan.changed == ["src/pay.py"]
    assert sorted(plan.added) == ["debug.log", "src/new.py"]
    assert plan.deleted == ["tests/test_pay.py"]
    assert any("deleted a test" in w for w in plan.warnings)
    assert any("debug.log" in w and "copied a secret" in w for w in plan.warnings)
    assert "-    return 1" in plan.diff and "+    return 2" in plan.diff

    result = apply(session, plan)
    assert sorted(result.written) == ["debug.log", "src/new.py", "src/pay.py"]
    assert result.removed == ["tests/test_pay.py"]
    assert f'STRIPE_KEY = "{STRIPE}"' in (project / "src" / "pay.py").read_text()  # real key restored
    assert "return 2" in (project / "src" / "pay.py").read_text()
    assert STRIPE not in (project / "debug.log").read_text()  # a copied secret stays fake
    assert (project / ".env").read_text().startswith(f"AWS_ACCESS_KEY_ID={AWS_ID}")


def test_conflict_is_not_overwritten(project, tmp_path):
    session = prepare(project, tmp_path / "copy")
    (tmp_path / "copy" / "README.md").write_text("Agent version\n")
    (project / "README.md").write_text("I changed this meanwhile\n")
    plan = review(session)
    assert plan.conflicts == ["README.md"]
    result = apply(session, plan)
    assert "README.md" in result.skipped
    assert (project / "README.md").read_text() == "I changed this meanwhile\n"


def test_symlink_from_agent_is_not_followed(project, tmp_path):
    session = prepare(project, tmp_path / "copy")
    (tmp_path / "copy" / "leak").symlink_to("/etc/hostname")
    plan = review(session)
    assert "leak" not in plan.added
    assert any("link" in w for w in plan.warnings)


def test_policy_leaves_files_out(project, tmp_path):
    policy = tmp_path / "p.json"
    policy.write_text(json.dumps({"deny_paths": [".env*"], "allow_hosts": ["api.anthropic.com"]}))
    session = prepare(project, tmp_path / "copy", str(policy))
    assert ".env" in session.skipped
    assert not (tmp_path / "copy" / ".env").exists()
    # A file left out is not a deletion.
    assert review(session).deleted == []


def test_copy_inside_project_is_refused(project):
    with pytest.raises(GuardError):
        prepare(project, project / "copy")


def test_json_policy():
    p = JsonPolicy.from_dict(
        {"allow_hosts": ["*.npmjs.org", "api.anthropic.com"], "deny_paths": ["**/*.pem"]}
    )
    assert p.allows_host("registry.npmjs.org") and p.allows_host("API.anthropic.com.")
    assert not p.allows_host("evil.com") and not p.allows_host("npmjs.org.evil.com")
    assert not p.allows_path("certs/a.pem") and not p.allows_path("a.pem") and p.allows_path("src/a.py")
    with pytest.raises(PolicyError):
        JsonPolicy.from_dict({"alow_hosts": []})


def test_cedar_policy(tmp_path):
    pytest.importorskip("cedarpy")
    from pathlib import Path

    policy = load_policy(Path(__file__).resolve().parents[2] / "guard" / "examples" / "policy.cedar")
    assert policy.allows_host("api.anthropic.com") and not policy.allows_host("evil.example")
    assert policy.allows_path("src/app.py") and not policy.allows_path(".env")
    assert not policy.allows_host('x" || true || "')


def test_run_dry_run_prints_isolated_docker_commands(project, tmp_path, capsys):
    session = prepare(project, tmp_path / "copy")
    policy = tmp_path / "p.json"
    policy.write_text("{}")
    code = cli.main(
        [
            "run",
            "--session",
            session.session_id,
            "--policy",
            str(policy),
            "--env",
            "ANTHROPIC_API_KEY",
            "--dry-run",
            "--",
            "claude",
            "-p",
            "fix the bug",
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "--internal" in out and "--read-only" in out and "--cap-drop ALL" in out
    assert f"{(tmp_path / 'copy').resolve()}:/work:rw" in out
    assert str(project) + ":" not in out  # the real project is never mounted
    assert "-e ANTHROPIC_API_KEY " in out


def test_apply_without_yes_and_no_tty_refuses(project, tmp_path, monkeypatch, capsys):
    session = prepare(project, tmp_path / "copy")
    (tmp_path / "copy" / "README.md").write_text("changed\n")
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert cli.main(["apply", "--session", session.session_id]) == 2
    assert (project / "README.md").read_text() == "Shop\n"
    assert cli.main(["apply", "--session", session.session_id, "--yes"]) == 0
    assert (project / "README.md").read_text() == "changed\n"


def test_bad_session_id():
    assert cli.main(["review", "--session", "../../etc"]) == 2

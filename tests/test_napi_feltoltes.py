"""A napi feltöltés szkriptje: mi kerül fel a „napi” ágra, és mi marad ki. (Helyi, eldobható tárolóval.)"""
import os
import subprocess

import pytest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "napi-feltoltes.sh")


@pytest.fixture
def repo(tmp_path):
    """Egy projekt egy mentéssel és egy „GitHubbal”, amely csak egy mappa; az értesítés parancsa álgépi."""
    tools, home = tmp_path / "bin", tmp_path / "home"
    project, remote = tmp_path.resolve() / "projekt", tmp_path / "github.git"
    for folder in (tools, home, project / "kapocs"):
        folder.mkdir(parents=True)
    (tools / "notify-send").write_text("#!/bin/sh\n")
    (tools / "notify-send").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("KAPOCS_", "GIT_"))}
    env.update(PATH=f"{tools}:{env['PATH']}", HOME=str(home), XDG_CONFIG_HOME=str(home), KAPOCS_PROJEKT=str(project),
               GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="p", GIT_AUTHOR_EMAIL="p@pelda.test",
               GIT_COMMITTER_NAME="p", GIT_COMMITTER_EMAIL="p@pelda.test")

    def run(*command):
        return subprocess.run(command, cwd=project, env=env, capture_output=True, text=True, timeout=60)

    run("git", "init", "-q", "--bare", str(remote))
    run("git", "init", "-q")
    run("git", "remote", "add", "origin", str(remote))
    (project / "kapocs/common.py").write_text('APP_VERSION = "9.9.9"\n')
    run("git", "add", "-A")
    assert run("git", "commit", "-q", "-m", "elso").returncode == 0
    (project / "kapocs/uj.py").write_text("a = 1\n")
    (project / "PKGBUILD").write_text("pkgname=kapocs\n")
    (project / "Új fájl.txt").write_text("")
    return project, run


def test_a_pkgbuild_is_felkerul_a_veletlen_fajl_nem(repo):
    _project, run = repo
    done = run("bash", SCRIPT)
    assert done.returncode == 0, done.stdout + done.stderr
    up = run("git", "ls-remote", "origin").stdout
    assert "refs/heads/napi" in up and "refs/heads/main" not in up
    run("git", "fetch", "-q", "origin", "napi")
    files = run("git", "ls-tree", "-r", "--name-only", "FETCH_HEAD").stdout.split()
    assert sorted(files) == ["PKGBUILD", "kapocs/common.py", "kapocs/uj.py"]
    assert "NEM kerülnek fel" in done.stdout and "Új fájl.txt" in done.stdout


def test_a_proba_semmit_nem_valtoztat(repo):
    _project, run = repo
    before = run("git", "status", "--porcelain").stdout, run("git", "rev-parse", "HEAD").stdout
    done = run("bash", SCRIPT, "--proba")
    assert done.returncode == 0 and "PKGBUILD" in done.stdout and "Új fájl.txt" in done.stdout, done.stderr
    assert (run("git", "status", "--porcelain").stdout, run("git", "rev-parse", "HEAD").stdout) == before
    assert run("git", "ls-remote", "origin").stdout == ""


def test_titkos_kulcsnal_megall(repo):
    project, run = repo
    (project / "kapocs/kulcs.pem").write_text("-----BEGIN " + "PRIVATE KEY-----\n")
    done = run("bash", SCRIPT)
    assert done.returncode == 1 and "Titkos kulcs" in done.stdout
    assert run("git", "ls-remote", "origin").stdout == ""

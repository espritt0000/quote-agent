"""push 직전 문서 점검 훅(.claude/hooks/check_docs.py): 임시 Git 저장소에서 폴더를 맞게 고르는지 본다."""
import runpy
import subprocess
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "check_docs.py"
stale_folders = runpy.run_path(str(HOOK))["stale_folders"]


def git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=repo, check=True, capture_output=True)


def commit(repo, *paths):
    for path in paths:
        file = repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("a") as f:
            f.write("x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "c")


def test_stale_folders(tmp_path):
    git(tmp_path, "init", "-q")
    commit(tmp_path, "agent/AGENTS.md", "rag/AGENTS.md", "evals/AGENTS.md", "agent/a.py", "free/b.py")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert stale_folders(tmp_path) == []

    # 안내와 같은 커밋이면 괜찮다. 결과 JSON만 바뀐 폴더와 AGENTS.md가 없는 폴더는 세지 않는다
    commit(tmp_path, "rag/r.py", "rag/AGENTS.md", "evals/results/a.json", "free/b.py")
    assert stale_folders(tmp_path) == []

    commit(tmp_path, "agent/nodes/q.py")  # 안내를 한 번도 안 고친 폴더
    commit(tmp_path, "rag/r.py")          # 안내를 고친 뒤에 코드가 또 바뀐 폴더 (쌓은 브랜치)
    assert stale_folders(tmp_path) == ["agent", "rag"]

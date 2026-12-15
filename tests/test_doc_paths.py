"""문서 속 경로 검사: AGENTS.md·ARCHITECTURE.md·README.md·docs/adr/·docs/design.md·docs/setup.md에 적힌 파일 경로가 저장소에 실제로 있는지 본다.

왜: 코딩 에이전트는 이 문서들을 보고 파일을 찾아간다. 파일 이름을 바꾸고 문서를 안 고치면 없는 파일을 찾아 헤맨다.
CI(.github/workflows/tests.yml)에서 PR마다 돈다. 직접 실행: python -m pytest tests/test_doc_paths.py

검사하는 것
- 상대 경로 링크 `[글](경로)`
- 백틱 안의 경로 중 폴더를 포함하거나 확장자가 있는 것 (예: `agent/nodes/quote.py`, `tests/test_quote.py`)
경로는 문서가 있는 폴더, 저장소 루트 순서로 찾고, 그래도 없으면 저장소 어딘가에 그 이름으로 끝나는 파일·폴더가 있는지 본다
(표 안에서 폴더를 앞에 적고 `graph.py`처럼 이름만 쓴 경우).

검사하지 않는 것: Git에 없는 파일(.env, output/, chroma_db/, 개인 문서), 양식(`<이름>`, `XX`, `*`), 명령·URL.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ["AGENTS.md", "ARCHITECTURE.md", "README.md", "CLAUDE.md", "docs/design.md", "docs/setup.md", *[str(p.relative_to(ROOT)) for p in ROOT.glob("*/AGENTS.md")],
        *[str(p.relative_to(ROOT)) for p in (ROOT / "docs" / "adr").glob("*.md")]]

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
CODE = re.compile(r"`([^`\s]+)`")
EXT = re.compile(r"\.(py|md|cs|json|yml|yaml|toml|txt|ini|sh|svg|png|xaml|html)$")
# Git에 올라가지 않거나 실행하면 생기는 경로 (.gitignore, .git/info/exclude와 맞춘다)
NOT_IN_GIT = (".env", "output/", "chroma_db/", "venv/", ".claude/launch.json", "CLAUDE.local.md", "docs/handoff.md",
              "docs/uipath-ops.md", "docs/learning-notes/", "checkpoints.db")
TEMPLATE = re.compile(r"[<>*]|XX|\.\.\.|^_")
SKIP_DIRS = {".git", "venv", ".venv", "__pycache__", "output", "chroma_db", "node_modules"}


def candidates(text):
    for m in LINK.finditer(text):
        target = m.group(1).split("#")[0]
        if target and not re.match(r"[a-z]+:", target):
            yield target
    for m in CODE.finditer(text):
        token = m.group(1).rstrip(".,")
        if re.match(r"[a-z]+:", token) or token.startswith(("-", "$", "@")):
            continue
        if ("/" in token or EXT.search(token)) and re.fullmatch(r"[\w./-]+", token):
            yield token


def skipped(path):
    return TEMPLATE.search(path) or any(part in path for part in NOT_IN_GIT)


def _all_paths():
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT)
        if not SKIP_DIRS.intersection(rel.parts):
            yield "/" + rel.as_posix()


ALL_PATHS = None


def exists(doc, path):
    global ALL_PATHS
    path = path.rstrip("/")
    if (ROOT / doc).parent.joinpath(path).exists() or ROOT.joinpath(path).exists():
        return True
    if ALL_PATHS is None:
        ALL_PATHS = list(_all_paths())
    return any(p.endswith("/" + path) for p in ALL_PATHS)


def missing_paths():
    found = []
    for doc in DOCS:
        if not (ROOT / doc).exists():
            continue
        text = (ROOT / doc).read_text(encoding="utf-8")
        for path in sorted(set(candidates(text))):
            if not skipped(path) and not exists(doc, path):
                found.append(f"{doc}: {path}")
    return found


def test_doc_paths_exist():
    missing = missing_paths()
    assert not missing, "문서에 적힌 경로가 저장소에 없다 (파일 이름을 바꿨으면 문서도 고친다):\n" + "\n".join(missing)


def test_checker_finds_broken_path(tmp_path):
    # 검사기 자체 확인: 없는 경로는 잡고, 양식·Git 밖 경로는 건너뛴다
    text = "`agent/graph.py` `agent/없는파일.py` [링크](docs/requirements.md#6) `<이름>_emails.json` `output/api.log`"
    paths = [p for p in candidates(text) if not skipped(p)]
    assert paths == ["docs/requirements.md", "agent/graph.py", "agent/없는파일.py"]
    assert [p for p in paths if not exists("AGENTS.md", p)] == ["agent/없는파일.py"]

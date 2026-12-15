"""push·PR 직전 훅: AGENTS.md를 마지막으로 고친 뒤에 코드가 바뀐 폴더를 알려 준다. 막지는 않는다.

Claude Code가 `git push`·`gh pr create`를 실행하기 직전에 부른다 (.claude/settings.json).
내용이 정말 낡았는지는 스크립트가 알 수 없어서 doc-check 스킬에 맡긴다.
직접 실행: python .claude/hooks/check_docs.py (출력이 없으면 알릴 것이 없다)
"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE = (".py", ".cs", ".xaml", ".sh", ".yml")  # 평가 결과 JSON·그림·글만 바뀐 것은 알리지 않는다


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, encoding="utf-8").stdout


def stale_folders(root):
    """main에 없는 커밋 중에서, 폴더의 AGENTS.md를 마지막으로 고친 커밋 뒤에 코드가 바뀐 폴더들."""
    stale = []
    for guide in sorted(root.glob("*/AGENTS.md")):
        folder = guide.parent.name
        # 브랜치 전체로 보지 않는 이유: 브랜치를 쌓으면 아래 브랜치에서 고친 안내 때문에 새 변경이 가려진다
        since = git(root, "log", "-1", "--format=%H", "origin/main..HEAD", "--", f"{folder}/AGENTS.md").strip() or "origin/main"
        changed = git(root, "diff", "--name-only", "--no-renames", "-z", f"{since}...HEAD", "--", folder)
        if any(path.endswith(CODE) for path in changed.split("\0")):
            stale.append(folder)
    return stale


def main():
    folders = stale_folders(ROOT)
    if folders:
        names = ", ".join(f"{f}/AGENTS.md" for f in folders)
        print(json.dumps({
            "systemMessage": f"문서 점검: 안내를 고친 뒤에 코드가 바뀐 폴더가 있다 ({names})",
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": f"{names}를 마지막으로 고친 뒤에 그 폴더의 코드가 바뀌었다. 아직 doc-check 스킬로 "
                                     "점검하지 않았다면 지금 점검하고, 고칠 것이 있으면 커밋해 다시 push한다. 이미 점검했으면 그대로 진행한다.",
            },
        }))  # json.dumps가 한글을 \uXXXX로 바꿔 Windows 콘솔 인코딩과 상관없이 전달된다


if __name__ == "__main__":
    main()

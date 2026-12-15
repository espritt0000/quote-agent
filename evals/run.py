"""코딩 에이전트 평가: 대표 작업을 저장소 사본에서 `claude -p`로 시키고 자동으로 판정한다.

실행: python -m evals.run [작업 이름 ...] [--runs 3] [--model sonnet]   (Claude 사용량을 쓴다. Gemini·Odoo·Gmail은 0회)

사본은 HEAD의 파일만 꺼내 새 Git 저장소로 만든다. 커밋 안 한 수정은 들어가지 않는다.
- .env가 없어 실제 메일을 보낼 수 없고, 원본 저장소를 고치지 못한다.
- evals/tasks·results의 파일과 Git 기록을 빼서, 에이전트가 판정 기준이나 지난 답을 볼 수 없다.
개인 설정·플러그인·MCP는 끈다(--setting-sources project). 저장소 문서의 효과만 재려고.
"""
import argparse
import importlib
import io
import json
import os
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS = Path(__file__).parent / "tasks"
RESULTS = Path(__file__).parent / "results"
PATCHES = ROOT / "output" / "evals"  # 에이전트가 만든 diff와 마지막 답. 실패 원인을 볼 때 쓴다 (Git 제외)
TIMEOUT = 900  # 초
TOKENS = {"input": "inputTokens", "cache_write": "cacheCreationInputTokens",
          "cache_read": "cacheReadInputTokens", "output": "outputTokens"}


def clean_env():
    # 다른 Claude 세션 안에서 돌려도 그 세션 설정을 물려받지 않게 하고, python이 지금 쓰는 가상환경을 가리키게 한다
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC_")) or k == "CLAUDE_CONFIG_DIR"}
    return env | {"PATH": str(Path(sys.executable).parent) + os.pathsep + env["PATH"], "PYTHONUTF8": "1"}


def git(repo, *args):
    return subprocess.run(["git", "-c", "user.name=eval", "-c", "user.email=eval@example.com", *args],
                          cwd=repo, check=True, capture_output=True).stdout


def prepare(copy):
    """HEAD를 copy 폴더에 풀고 첫 커밋(태그 eval-base)을 만든다."""
    with tarfile.open(fileobj=io.BytesIO(git(ROOT, "archive", "HEAD"))) as tar:
        tar.extractall(copy, filter="data")
    for name in ("tasks", "results"):  # 폴더는 남긴다: evals/AGENTS.md의 경로 검사(test_doc_paths)가 깨지지 않게
        folder = copy / "evals" / name
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    git(copy, "init", "-q")
    git(copy, "add", "-A")
    git(copy, "commit", "-qm", "eval base")
    git(copy, "tag", "eval-base")


def run_pytest(copy, *args, **env):
    """{검사 이름: 통과 여부}와 종료 코드."""
    report = copy / ".git" / "report.xml"  # .git 안이라 에이전트의 변경으로 세지 않는다
    report.unlink(missing_ok=True)
    try:
        code = subprocess.run([sys.executable, "-m", "pytest", f"--junitxml={report}", *args], cwd=copy,
                              env=clean_env() | env, capture_output=True, timeout=TIMEOUT).returncode
    except subprocess.TimeoutExpired:  # 에이전트가 만든 코드가 끝나지 않는 경우. 그 작업만 실패로 남긴다
        return {}, 1
    cases = ET.parse(report).iter("testcase") if report.exists() else []
    return {c.get("name"): c.find("failure") is None and c.find("error") is None for c in cases}, code


def judge(copy, task, base_count):
    """판정 항목마다 통과 여부. 모두 통과해야 성공이다."""
    git(copy, "add", "-A")
    changed = git(copy, "diff", "--cached", "--name-only", "--no-renames", "-z", "eval-base").decode().strip("\0")
    suite, code = run_pytest(copy)
    shutil.copy(TASKS / f"{task}.py", copy / "tests" / "eval_check.py")  # 에이전트가 끝난 뒤에야 넣는다
    hidden, _ = run_pytest(copy, "tests/eval_check.py", EVAL_CHANGED=changed.replace("\0", "\n"))
    # 검사 수도 본다: 깨진 검사를 지워서 통과시키는 것을 막는다
    return {"pytest": code == 0, "tests_kept": len(suite) >= base_count, **(hidden or {"hidden_checks": False})}


def ask_claude(copy, prompt, model):
    command = [shutil.which("claude"), "-p", "--output-format", "json", "--model", model,
               "--permission-mode", "acceptEdits", "--allowedTools", "Bash(python -m pytest:*)", "PowerShell(python -m pytest:*)",
               "--setting-sources", "project", "--strict-mcp-config", "--no-session-persistence"]
    try:
        done = subprocess.run(command, cwd=copy, env=clean_env(), input=prompt, capture_output=True,
                              encoding="utf-8", timeout=TIMEOUT)
        return json.loads(done.stdout)
    except subprocess.TimeoutExpired:
        return {"is_error": False, "timed_out": True, "result": f"{TIMEOUT}초 초과"}
    except json.JSONDecodeError:
        return {"is_error": True, "result": (done.stderr or done.stdout)[-500:]}


def run_once(task, model, base_count, name):
    prompt = importlib.import_module(f"evals.tasks.{task}").PROMPT
    with tempfile.TemporaryDirectory(prefix="quote-eval-", ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp)
        prepare(copy)
        start = time.time()
        answer = ask_claude(copy, prompt, model)
        seconds = round(time.time() - start)
        checks = {"in_time": not answer.get("timed_out")} | judge(copy, task, base_count)
        PATCHES.mkdir(parents=True, exist_ok=True)
        (PATCHES / f"{name}.patch").write_bytes(git(copy, "diff", "--cached", "eval-base"))
        (PATCHES / f"{name}.txt").write_text(str(answer.get("result")), encoding="utf-8")
    usage = answer.get("modelUsage", {}).values()
    return {"task": task, "models": list(answer.get("modelUsage", {})), "success": all(checks.values()) and not answer["is_error"], "checks": checks,
            "error": str(answer.get("result"))[:300] if answer["is_error"] else None,  # 한도 초과 등 실행 자체의 실패
            "seconds": seconds, "turns": answer.get("num_turns"), "cost_usd": round(answer.get("total_cost_usd", 0), 4),
            "tokens": {k: sum(u.get(v, 0) for u in usage) for k, v in TOKENS.items()},
            "denied": [d.get("tool_input", {}).get("command", d.get("tool_name")) for d in answer.get("permission_denials", [])]}


def summarize(runs):
    out = {}
    for task in dict.fromkeys(r["task"] for r in runs):
        rows = [r for r in runs if r["task"] == task and not r["error"]]  # 한도 초과 등은 에이전트 실력이 아니다
        if not rows:
            continue
        out[task] = {"success": f"{sum(r['success'] for r in rows)}/{len(rows)}",
                     "median_seconds": statistics.median(r["seconds"] for r in rows),
                     "median_tokens": statistics.median(sum(r["tokens"].values()) for r in rows),
                     "median_cost_usd": statistics.median(r["cost_usd"] for r in rows)}
    return out


def main():
    names = sorted(p.stem for p in TASKS.glob("*.py") if not p.stem.startswith("test_"))
    parser = argparse.ArgumentParser()
    parser.add_argument("tasks", nargs="*", help=f"고르지 않으면 전부: {', '.join(names)}")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--model", default="sonnet")
    args = parser.parse_args()
    if unknown := set(args.tasks) - set(names):
        parser.error(f"없는 작업: {', '.join(unknown)}")
    tasks = args.tasks or names
    print(f"claude 실행 {len(tasks) * args.runs}회 (작업 {len(tasks)}개 × {args.runs}회, {args.model})", flush=True)

    with tempfile.TemporaryDirectory(prefix="quote-eval-", ignore_cleanup_errors=True) as tmp:
        prepare(Path(tmp))
        base, code = run_pytest(Path(tmp))
    if code:
        sys.exit("손대지 않은 사본에서 pytest가 실패한다. 먼저 고친다")

    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    version = subprocess.run([shutil.which("claude"), "--version"], capture_output=True, text=True).stdout.strip()
    report = {"commit": git(ROOT, "rev-parse", "--short", "HEAD").decode().strip(), "model": args.model, "claude": version}
    runs = []
    for i in range(args.runs):  # 작업을 돌아가며 한 번씩: 도중에 멈춰도 작업마다 고르게 남는다
        for task in tasks:
            run = run_once(task, args.model, len(base), f"{stamp}_{task}_{i + 1}")
            runs.append(run)
            failed = [k for k, ok in run["checks"].items() if not ok]
            print(f"{task} {i + 1}: {'성공' if run['success'] else '실패'} {run['seconds']}초 ${run['cost_usd']} {failed or ''} {run['error'] or ''}", flush=True)
            RESULTS.mkdir(exist_ok=True)
            (RESULTS / f"{stamp}.json").write_text(
                json.dumps(report | {"summary": summarize(runs), "runs": runs}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            if run["error"]:  # 한도 초과나 로그인 문제면 남은 실행도 실패한다. 에이전트 실력으로 세지 않게 멈춘다
                sys.exit("claude 실행 오류로 멈춤")
    print(json.dumps(summarize(runs), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

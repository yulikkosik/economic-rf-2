"""Bounded, manual Gemini consultation; no repository write or tool execution."""
import argparse
import json
import os
from pathlib import Path
import urllib.request
import urllib.error

MODEL = "gemini-3.5-flash-lite"
URL = "https://generativelanguage.googleapis.com/v1beta/models/" + MODEL + ":generateContent"
ROOT = Path(__file__).resolve().parents[1]

def build_payload(profile, task):
    if not task.strip() or len(task) > 4000 or len(profile) > 12000:
        raise ValueError("Task/profile empty or exceeds allowed size")
    return {
        "systemInstruction": {"parts": [{"text": profile}]},
        "contents": [{"role": "user", "parts": [{"text": task}]}],
        "generationConfig": {"maxOutputTokens": 2000, "candidateCount": 1},
    }

def extract(response):
    candidates = response.get("candidates", [])
    if not candidates:
        raise ValueError("No candidate returned")
    c = candidates[0]
    if c.get("finishReason") != "STOP":
        raise ValueError("Incomplete or blocked response")
    text = "\n".join(p["text"] for p in c.get("content", {}).get("parts", [])
                     if isinstance(p.get("text"), str) and not p.get("thought"))
    if not text.strip():
        raise ValueError("Empty response")
    return text

def self_test():
    p = build_payload("profile", "task")
    assert p["generationConfig"]["maxOutputTokens"] == 2000
    assert "tools" not in p
    assert extract({"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"text": "hidden", "thought": True}, {"text": "ok"}]}}]}) == "ok"
    for invalid in ({}, {"candidates": [{"finishReason": "MAX_TOKENS"}]},
                    {"candidates": [{"finishReason": "STOP"}]}):
        try:
            extract(invalid)
        except ValueError:
            continue
        raise AssertionError("Invalid response accepted")
    for task in ("", "x" * 4001):
        try:
            build_payload("profile", task)
        except ValueError:
            continue
        raise AssertionError("Invalid task accepted")
    print("Offline tests passed")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    self_test()
    if not args.live:
        return
    if os.environ.get("ENGIE_APPROVED") != "true":
        raise SystemExit("Explicit approval required")
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        raise SystemExit("GEMINI_API_KEY not configured")
    profile = (ROOT / "docs/engie-gemini/profile.md").read_text(encoding="utf-8")
    task = os.environ.get("ENGIE_TASK", "")
    payload = build_payload(profile, task)
    request = urllib.request.Request(URL, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("Response exceeds size limit")
        result = json.loads(raw)
        answer = extract(result)
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"Gemini HTTP {exc.code}; no automatic retry") from None
    except (urllib.error.URLError, ValueError, TimeoutError):
        raise SystemExit("Gemini request failed or response invalid") from None
    out = ROOT / "engie-gemini-output"
    out.mkdir(exist_ok=True)
    (out / "report.json").write_text(json.dumps({
        "status": "candidate_unverified", "model": MODEL,
        "run_id": os.environ.get("GITHUB_RUN_ID", ""),
        "response": answer, "usage": result.get("usageMetadata", {})
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Candidate report created; review required.")

if __name__ == "__main__":
    main()

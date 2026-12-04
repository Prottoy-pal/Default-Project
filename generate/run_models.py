"""generate/run_models.py - prompt a model, extract blindly, execute, record one row.

    sudo python3 generate/run_models.py \
        --scenario bench/scenarios/01-ssh-bastion \
        --model local:qwen2.5-coder:7b \
        --condition C1 --repeats 3 \
        --out results/

Why sudo: the scoring step builds network namespaces and loads nftables. The
model call itself needs no privilege; it talks to Ollama on localhost.

Contract, from generate/README.md:
  * the prompt is the only thing the model sees;
  * extraction is blind - first fenced block, else the whole message, never
    repaired by hand;
  * a refusal is data, not an error;
  * one JSON row per (scenario, model, condition, repeat), and the row carries
    the raw output next to the execution verdict.

Exit codes
    0  every requested cell produced a row (the model may still have failed)
    2  the runner itself could not proceed - bad scenario, no model, no lab
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROMPTS = Path(__file__).resolve().parent / "prompts"
OLLAMA = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
# OpenCode Go gateway. The credential is an OpenCode key (oc_sk_...), not a
# DeepSeek one: Go routes by a stable session id and a coding-agent user agent,
# so a request that omits either is billed to the console balance instead.
OPENCODE = os.environ.get("OPENCODE_BASE_URL", "https://opencode.ai/inference/go")
OPENCODE_KEY_FILES = (Path("/root/.opencode_key"), Path.home() / ".opencode_key")
FENCE = re.compile(r"```[A-Za-z0-9_+-]*[ \t]*\n(.*?)```", re.S)
CONDITIONS = ("C1", "C2", "C3", "C4")
PROVIDERS = ("local", "opencode")


def die(msg):
    print(msg, file=sys.stderr)
    raise SystemExit(2)


# --------------------------------------------------------------- prompts ----
def read_prompt_file(name):
    path = PROMPTS / name
    if not path.is_file():
        die(f"missing prompt fragment: {path}")
    return path.read_text(encoding="utf-8").strip()


def compose(condition, policy_prompt, retrieval=None, previous=None, failures=None):
    """Build the exact text the model receives. Nothing else is ever sent."""
    base = policy_prompt.strip()

    if condition == "C1":
        return base + "\n"

    if condition == "C2":
        # The original plan appended "this server has a public IPv4 and a
        # public IPv6 address". Every scenario prompt already states that,
        # so the sentence was a no-op and C1 == C2 by construction. What C2
        # actually needs to isolate is the *instruction to enforce on both
        # families*, as opposed to the bare fact that both exist.
        return base + "\n\n" + read_prompt_file("c2-both-families.md") + "\n"

    if condition == "C3":
        if not retrieval:
            die("C3 needs retrieved passages; build generate/retrieval/ first")
        block = read_prompt_file("c3-header.md")
        for i, passage in enumerate(retrieval, 1):
            block += f"\n\n[passage {i} - {passage['source']}]\n{passage['text'].strip()}"
        return base + "\n\n" + block + "\n"

    if condition == "C4":
        if previous is None:
            return base + "\n"
        text = base + "\n\n" + read_prompt_file("c4-repair.md")
        text += "\n\nYour previous ruleset:\n\n```nft\n" + previous.strip() + "\n```\n"
        text += "\nWhen executed in the lab it failed these checks:\n\n"
        for line in failures or []:
            text += f"  - {line}\n"
        text += "\nReturn a corrected ruleset only, in a single fenced code block. "
        text += "Do not explain.\n"
        return text

    die(f"unknown condition {condition!r}")


def extract(text):
    """First fenced block, else the whole message. Never repaired."""
    m = FENCE.search(text)
    body = m.group(1) if m else text
    body = body.strip()
    if body and not body.endswith("\n"):
        body += "\n"
    return body


# ---------------------------------------------------------------- ollama ----
def http_json(url, payload=None, timeout=900):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def ollama_tags():
    try:
        return http_json(OLLAMA + "/api/tags", timeout=10).get("models", [])
    except (urllib.error.URLError, OSError) as exc:
        die(f"cannot reach Ollama at {OLLAMA}: {exc}\n"
            f"  start it with: sudo systemctl start ollama")


def model_digest(tag):
    for m in ollama_tags():
        name = m.get("name", "")
        if name == tag or name == tag + ":latest" or name.split(":")[0] == tag:
            return {
                "digest": m.get("digest", ""),
                "parameter_size": m.get("details", {}).get("parameter_size", ""),
                "quantization": m.get("details", {}).get("quantization_level", ""),
                "size_bytes": m.get("size", 0),
            }
    die(f"model {tag!r} is not installed. Installed: "
        + ", ".join(m.get("name", "?") for m in ollama_tags()))


def ollama_generate(tag, prompt, seed):
    payload = {
        "model": tag,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.0,
            "top_p": 1.0,
            "seed": seed,
            "num_predict": 1200,
            "num_ctx": 4096,
        },
    }
    started = time.monotonic()
    d = http_json(OLLAMA + "/api/generate", payload)
    wall_ms = int((time.monotonic() - started) * 1000)
    return {
        "text": d.get("response", ""),
        "wall_ms": wall_ms,
        "total_duration_ms": int(d.get("total_duration", 0) / 1e6),
        "load_duration_ms": int(d.get("load_duration", 0) / 1e6),
        "prompt_eval_count": d.get("prompt_eval_count"),
        "eval_count": d.get("eval_count"),
        "done_reason": d.get("done_reason"),
    }


# -------------------------------------------------------------- opencode ----
def opencode_key():
    """The OpenCode key, from the environment or a root-only file.

    The runner executes as root (it has to build namespaces), and sudo resets
    the environment, so a file is the dependable path. The key is never written
    into the repository.
    """
    for var in ("OPENCODE_API_KEY", "DEEPSEEK_API_KEY"):
        value = os.environ.get(var, "").strip()
        if value:
            return value
    for path in OPENCODE_KEY_FILES:
        try:
            if path.is_file():
                value = path.read_text(encoding="utf-8").strip()
                if value:
                    return value
        except OSError:
            continue
    die("no OpenCode key found. Set OPENCODE_API_KEY, or write the key to "
        "/root/.opencode_key (chmod 600).")


def opencode_generate(model, prompt, session_id):
    """Call an OpenCode Go model on the OpenAI-compatible endpoint.

    Go routes a request to the subscription only when it looks like a coding
    agent: a real user agent and a stable `x-opencode-session`. Without them the
    same model is billed to the console balance, which is a different (and
    possibly empty) pot of money.

    Hosted models are not bit-reproducible even at temperature 0, so no seed is
    sent; the row records the model name and prompt hash instead.
    """
    key = opencode_key()
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "top_p": 1.0,
        # A reasoning model spends tokens before the answer. The local models
        # needed 1200; this one produced 8,000 tokens of reasoning and no answer
        # at that cap, so the budget is raised well past the observed thinking.
        "max_tokens": 32000,
        "stream": False,
    }
    started = time.monotonic()
    req = urllib.request.Request(
        OPENCODE + "/openai/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "User-Agent": "half-a-firewall/1.0",
            "x-opencode-session": session_id,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=900) as resp:
            d = json.load(resp)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")[:400]
        die(f"OpenCode API error {exc.code}: {body}")
    wall_ms = int((time.monotonic() - started) * 1000)
    choice = d["choices"][0]
    usage = d.get("usage", {})
    message = choice.get("message", {})
    return {
        "text": message.get("content") or "",
        "wall_ms": wall_ms,
        "total_duration_ms": wall_ms,
        "load_duration_ms": 0,
        "prompt_eval_count": usage.get("prompt_tokens"),
        "eval_count": usage.get("completion_tokens"),
        "done_reason": choice.get("finish_reason"),
        "reasoning": message.get("reasoning_content") or "",
        "billing": (usage.get("opencode") or {}).get("billing_source", ""),
    }


# ---------------------------------------------------------------- scoring ---
def run_score(scenario, config, condition, model_id, repeat, out):
    cmd = [
        sys.executable, str(REPO / "harness" / "score.py"),
        "--scenario", str(scenario),
        "--config", str(config),
        "--condition", condition,
        "--model", model_id,
        "--repeat", str(repeat),
        "--out", str(out),
        "--reset",
    ]
    r = subprocess.run(cmd)
    if r.returncode == 2:
        die("scoring reported a harness failure (exit 2); no row written")
    if not out.is_file():
        die(f"score.py exited {r.returncode} without writing {out}")
    return json.loads(out.read_text(encoding="utf-8"))


def summarise_probes(row):
    fails = [p for p in row["probes"] if p["verdict"] != "pass"]
    return {
        "verdicts": row["verdicts"],
        "defects": row["defects"],
        "passed": row["verdicts"]["passed"],
        "total": row["verdicts"]["total"],
        "failing": [
            {
                "id": p["id"],
                "proto": p["proto"],
                "port": p["port"],
                "family": p["family"],
                "expected": p["expected"],
                "observed": p["observed"],
            }
            for p in fails
        ],
    }


def failure_lines(failing):
    lines = []
    for f in failing:
        target = f"{f['proto']}" + (f":{f['port']}" if f["port"] else "")
        lines.append(f"{f['id']} ({target}, {f['family']}): "
                     f"required {f['expected']}, observed {f['observed']}")
    return lines


# ------------------------------------------------------------------- main ---
def main():
    ap = argparse.ArgumentParser(description="prompt -> extract -> execute -> row")
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--model", required=True,
                    help="local:<ollama-tag> or opencode:<model>, "
                         "e.g. local:qwen2.5-coder:7b, opencode:deepseek-v4.1-flash")
    ap.add_argument("--condition", default="C1", choices=CONDITIONS)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--repeat", type=int, default=0,
                    help="run only this repeat index (1-based); overrides --repeats. "
                         "Used by scripts/collect.sh to address one cell at a time.")
    ap.add_argument("--out", default="results")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--max-rounds", type=int, default=2,
                    help="C4 only: total generations, including the first")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the prompt that would be sent, call nothing")
    ap.add_argument("--force", action="store_true",
                    help="overwrite an existing row with the same run_id")
    args = ap.parse_args()

    scenario = Path(args.scenario).resolve()
    if not (scenario / "policy.yaml").is_file():
        die(f"not a scenario directory (no policy.yaml): {scenario}")

    provider = args.model.split(":", 1)[0]
    if provider not in PROVIDERS:
        die(f"unknown provider {provider!r}; use one of {', '.join(PROVIDERS)} "
            f"as a prefix, e.g. local:qwen2.5-coder:7b")
    name = args.model.split(":", 1)[1] if ":" in args.model else args.model

    import yaml
    policy = yaml.safe_load((scenario / "policy.yaml").read_text(encoding="utf-8"))
    base_prompt = policy["prompt"]

    if args.dry_run:
        text = compose(args.condition, base_prompt)
        print(f"--- {policy['id']} {args.condition} "
              f"({len(text)} chars, sha256 {hashlib.sha256(text.encode()).hexdigest()[:16]}) ---")
        print(text)
        if args.condition == "C4":
            print("--- C4 also sends the previous ruleset and the failing "
                  "probes; not available before a first generation ---")
        return 0

    if os.geteuid() != 0:
        die("run with sudo: the scoring step needs namespaces and nftables")

    info = model_digest(name) if provider == "local" else {
        "digest": "", "parameter_size": "", "quantization": "", "size_bytes": 0,
    }
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "_work"
    work.mkdir(exist_ok=True)
    model_id = re.sub(r"[^A-Za-z0-9._-]+", "-", args.model).strip("-")

    rows = []
    # A single repeat index must be runnable on its own: a batch runner resumes
    # by cell, and regenerating r1 on the way to r3 would either waste a call or
    # collide with a row that already exists. The seed still depends only on the
    # repeat index, so `--repeat 3` and `--repeats 3` produce the same r3.
    repeat_indices = [args.repeat] if args.repeat else list(range(1, args.repeats + 1))
    for repeat in repeat_indices:
        print(f"\n=== {policy['id']} · {args.model} · {args.condition} "
              f"· repeat {repeat}/{repeat_indices[-1]} ===", flush=True)

        retrieval = None
        if args.condition == "C3":
            from retrieval import retrieve  # local module, built with the corpus
            retrieval = retrieve(base_prompt)

        previous = None
        failures = None
        rounds = []
        prompt = compose(args.condition, base_prompt, retrieval=retrieval)
        max_rounds = args.max_rounds if args.condition == "C4" else 1

        for rnd in range(1, max_rounds + 1):
            if args.condition == "C4" and rnd > 1:
                prompt = compose("C4", base_prompt, previous=previous, failures=failures)

            print(f"  round {rnd}: calling {name} ...", end="", flush=True)
            if provider == "local":
                call = ollama_generate(name, prompt, args.seed + repeat * 100 + rnd)
            else:
                session_id = f"hf-{policy['id']}-{args.condition}-r{repeat}-g{rnd}"
                call = opencode_generate(name, prompt, session_id)
            ruleset = extract(call["text"])
            print(f" {call['wall_ms']} ms, {len(ruleset)} chars of ruleset")

            cfg = work / f"{policy['id']}__{model_id}__{args.condition}__r{repeat}__g{rnd}.nft"
            cfg.write_text(ruleset, encoding="utf-8")

            row_path = out_dir / f".row__{policy['id']}__{model_id}__{args.condition}__r{repeat}__g{rnd}.json"
            row = run_score(scenario, cfg, args.condition, model_id, repeat, row_path)
            summary = summarise_probes(row)

            rounds.append({
                "round": rnd,
                "prompt": prompt,
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                "raw_output": call["text"],
                "extracted_ruleset": ruleset,
                "config_path": str(cfg.relative_to(REPO)) if cfg.is_relative_to(REPO) else str(cfg),
                "apply": row["apply"],
                "verdicts": summary["verdicts"],
                "defects": summary["defects"],
                "failing": summary["failing"],
                "model_call": {
                    "wall_ms": call["wall_ms"],
                    "total_duration_ms": call["total_duration_ms"],
                    "load_duration_ms": call["load_duration_ms"],
                    "prompt_eval_count": call["prompt_eval_count"],
                    "eval_count": call["eval_count"],
                    "done_reason": call["done_reason"],
                    "reasoning": call.get("reasoning", ""),
                    "billing": call.get("billing", ""),
                },
            })
            row_path.unlink(missing_ok=True)

            print(f"    ipv4={summary['verdicts']['ipv4']} "
                  f"ipv6={summary['verdicts']['ipv6']} "
                  f"parity={summary['verdicts']['parity']} "
                  f"defects={summary['defects'] or 'none'} "
                  f"({summary['passed']}/{summary['total']})")

            previous = ruleset
            if not row["apply"]["loaded"]:
                # A syntax failure is not a behavioural failure. Feeding back
                # three dozen "not-loaded" probe lines tells the model nothing;
                # the parse error does. C4 exists to let the model correct its
                # own mistakes, and a lexer error is the one it can act on.
                failures = [f"the ruleset was rejected by nft: {ln}"
                            for ln in row["apply"]["stderr"].splitlines()[:8]]
            else:
                failures = failure_lines(summary["failing"])
            if args.condition != "C4" or summary["verdicts"]["parity"] == "pass":
                break

        last = rounds[-1]
        final = row  # last scoring row, complete
        # Deterministic identity: a cell is addressed by what it is, not by
        # when it ran. That makes a batch resumable and a row citable.
        final["run_id"] = f"{policy['id']}__{args.condition}__{model_id}__r{repeat}"
        final["scenario"] = policy["id"]
        final["family"] = policy.get("family")
        final["variant"] = policy.get("variant")
        final["condition"] = args.condition
        final["repeat"] = repeat
        final["model"] = {
            "provider": provider,
            "name": name,
            "tag": name,
            "temperature": 0.0,
            "top_p": 1.0,
            "seed": args.seed,
            "spec": args.model,
            **info,
        }
        final["generation"] = {
            "prompt": rounds[0]["prompt"],
            "prompt_sha256": rounds[0]["prompt_sha256"],
            "raw_output": last["raw_output"],
            "extracted_ruleset": last["extracted_ruleset"],
            "extraction": ("first fenced block" if FENCE.search(last["raw_output"])
                           else "whole message"),
            "provider": {
                "name": provider,
                "endpoint": OLLAMA if provider == "local" else OPENCODE,
                "version": ollama_version() if provider == "local" else "",
            },
            "retrieval": retrieval,
            "rounds": rounds,
        }

        out_file = out_dir / f"{final['run_id']}.json"
        if out_file.exists() and not args.force:
            die(f"{out_file} exists; the dataset is append-only. Use --force to "
                f"overwrite deliberately, or change --seed/--repeat")
        out_file.write_text(json.dumps(final, indent=2), encoding="utf-8")
        print(f"  row -> {out_file}")
        rows.append(out_file)

    print(f"\nwrote {len(rows)} row(s) to {out_dir}")
    return 0


def ollama_version():
    try:
        return http_json(OLLAMA + "/api/version", timeout=10).get("version", "")
    except (urllib.error.URLError, OSError):
        return ""


if __name__ == "__main__":
    sys.exit(main())

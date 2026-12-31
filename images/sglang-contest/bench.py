"""OpenAI SSE burst benchmark. Requires Python 3.9+, optionally transformers.

Each round starts C simultaneous requests. Only completed streams with usage,
a finish reason and [DONE] count as successful. No retries or warmups. TTFT
measures first non-empty content/reasoning, TPOT the remaining elapsed time
to last content divided by generated tokens minus one. These are client-side
estimates (SSE chunks can contain several tokens). Usage is authoritative.
"""
import argparse
import concurrent.futures as cf
import datetime
import json
import math
import os
import random
import re
import secrets
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request


clock = time.perf_counter


def series(spec):
    values = []
    for part in spec.split(","):
        lo, _, hi = part.partition("-")
        values.extend(range(int(lo), int(hi or lo) + 1))
    if not values or min(values) <= 0:
        raise argparse.ArgumentTypeError("positive numbers or ascending ranges required")
    return values


def prompt(n, seed, tok, needle):
    """Unique random prefixes reduce cache reuse. Needle is halfway through."""
    rng = random.Random(seed)
    key = str(rng.randrange(10000000, 100000000))
    start = f"Document {seed:08x}\n"
    mid = f"\nThe hidden verification code is {key}.\n" if needle else "\n"
    end = ("\nRepeat only the eight-digit hidden verification code.\nAnswer: "
           if needle else "\nList integers starting at one, separated by spaces.\n1 2 3")
    # Small common words generally take one token with Qwen BPE.
    words = "red blue green white black brown gold pink tree dog car house sky sea fish bird".split()
    text = "".join(" " + rng.choice(words) for _ in range(n))
    if tok is not None:
        enc = lambda x: tok.encode(x, add_special_tokens=False)
        head, marker, tail = map(enc, (start, mid, end))
        count = n - len(head) - len(marker) - len(tail)
        if count < 0:
            raise ValueError("input target too small for prompt")
        ids = enc(text)[:count]
        if len(ids) != count:
            raise ValueError("insufficient filler tokens")
        cut = count // 2
        text = tok.decode(head + ids[:cut] + marker + ids[cut:] + tail,
                          clean_up_tokenization_spaces=False)
    else:
        cut = text.find(" ", len(text) // 2)
        text = start + text[:cut] + mid + text[cut:] + end
    return text, key if needle else None


def classify(message, default):
    s = message.lower()
    if any(x in s for x in ("out of memory", "hiperroroutofmemory", "cuda oom")):
        return "oom"
    if any(x in s for x in ("context length", "context_length", "too many tokens", "input too long")):
        return "context_limit"
    return default


class BadStream(Exception):
    pass


def request(args, seed, text, key, barrier, deadline):
    obj = dict(model=args.model, max_tokens=args.output, temperature=0,
               stream=True, stream_options={"include_usage": True})
    if args.chat:
        obj["messages"] = [{"role": "user", "content": text}]
    else:
        obj["prompt"] = text
    if not args.needle and not args.allow_stop:
        obj["ignore_eos"] = True
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if os.environ.get("OPENAI_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["OPENAI_API_KEY"]
    path = "/chat/completions" if args.chat else "/completions"
    req = urllib.request.Request(args.base_url.rstrip("/") + path,
                                 json.dumps(obj).encode(), headers)
    rec = dict(seed=seed, status="ok", finish=None, http=None, prompt_tokens=None,
               completion_tokens=None, ttft_ms=None, tpot_ms=None, done=False)
    first = last = None
    answer = []
    barrier.wait(timeout=30)
    start = clock()
    stop = min(deadline, start + args.timeout)
    try:
        if start >= stop:
            raise TimeoutError()
        with urllib.request.urlopen(req, timeout=stop-start) as response:
            rec["http"] = response.status
            for raw in response:
                now = clock()
                if now >= stop:
                    raise TimeoutError()
                if not raw.startswith(b"data:"):
                    continue
                payload = raw[5:].strip()
                if payload == b"[DONE]":
                    rec["done"] = True
                    break
                event = json.loads(payload)
                if event.get("error"):
                    raise BadStream(classify(str(event["error"]), "server_error"))
                usage = event.get("usage") or {}
                for field in ("prompt_tokens", "completion_tokens"):
                    if field in usage:
                        rec[field] = usage[field]
                for item in event.get("choices") or []:
                    delta = item.get("delta") or {}
                    chunk = item.get("text") or delta.get("content") or ""
                    if chunk or delta.get("reasoning_content") or delta.get("reasoning"):
                        first = first or now
                        last = now
                    answer.append(chunk)
                    if item.get("finish_reason"):
                        rec["finish"] = item["finish_reason"]
        if not rec["done"]:
            raise BadStream("missing_done")
        if rec["finish"] not in ("stop", "length"):
            raise BadStream("missing_finish" if not rec["finish"] else "bad_finish")
        if first is None:
            raise BadStream("empty_stream")
        if not all(isinstance(rec[k], int) and rec[k] > 0 for k in ("prompt_tokens","completion_tokens")):
            raise BadStream("missing_usage")
        if key:
            final = "".join(answer).split("</think>")[-1]
            rec["needle_hit"] = bool(re.search(r"(?<!\d)" + key + r"(?!\d)", final))
            if not rec["needle_hit"]:
                raise BadStream("needle_miss")
        elif not args.allow_stop and rec["completion_tokens"] != args.output:
            raise BadStream("output_length")
    except BadStream as exc:
        rec["status"] = str(exc)
    except urllib.error.HTTPError as exc:
        rec["http"] = exc.code
        try:
            body = exc.read(4096).decode(errors="replace")
        except Exception:
            body = ""
        finally:
            exc.close()
        rec["status"] = classify(body, "http_" + str(exc.code))
    except Exception as exc:
        cause = getattr(exc, "reason", exc)
        rec["status"] = ("timeout" if isinstance(cause, TimeoutError) else
                         "invalid_sse" if isinstance(exc, (ValueError, AttributeError, TypeError))
                         else type(cause).__name__)
    rec["latency_ms"] = round((clock()-start)*1000, 3)
    if first is not None:
        rec["ttft_ms"] = round((first-start)*1000, 3)
        count = rec["completion_tokens"]
        if isinstance(count, int) and count > 1 and last > first:
            rec["tpot_ms"] = round((last-first)*1000/(count-1), 4)
    return rec


def summarize(records, elapsed):
    ok = [r for r in records if r["status"] == "ok"]
    errors = {}
    for rec in records:
        if rec["status"] != "ok":
            errors[rec["status"]] = errors.get(rec["status"], 0) + 1
    out = dict(requests=len(records), success=len(ok), errors=errors,
               elapsed_s=round(elapsed, 5), req_s=round(len(ok)/elapsed, 4),
               output_tok_s=round(sum(r["completion_tokens"] for r in ok)/elapsed, 3))
    for key in ("prompt_tokens", "completion_tokens", "ttft_ms", "tpot_ms", "latency_ms"):
        a = sorted(r[key] for r in ok if r[key] is not None)
        out[key] = dict(samples=len(a), min=a[0], max=a[-1],
                        p50=statistics.median(a), p95=a[math.ceil(.95*len(a))-1]) if a else None
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base-url", default="http://127.0.0.1:30000/v1")
    p.add_argument("--model", required=True)
    p.add_argument("--concurrency", type=series, default="1-32")
    p.add_argument("--inputs", type=series, default="128")
    p.add_argument("--output", type=int, default=64)
    p.add_argument("--rounds", type=int, default=2)
    p.add_argument("--timeout", type=float, default=120)
    p.add_argument("--budget", type=float, default=1800)
    p.add_argument("--jsonl", required=True)
    p.add_argument("--tokenizer", help="local tokenizer directory")
    p.add_argument("--chat", action="store_true")
    p.add_argument("--allow-stop", action="store_true", help="permit early EOS")
    p.add_argument("--needle", action="store_true", help="look for unique 8-digit code in answer")
    p.add_argument("--seed", type=int)
    p.add_argument("--fail-fast", action="store_true")
    args = p.parse_args(argv)
    if min(args.output,args.rounds,args.budget,args.timeout) <= 0 or max(args.concurrency)>256:
        p.error("invalid limits")
    deadline = clock() + args.budget
    tok = None
    if args.tokenizer:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(args.tokenizer, local_files_only=True)
    run = secrets.token_hex(8)
    rng = random.Random(args.seed)
    failed = False
    with open(args.jsonl, "a", encoding="utf8") as f:
        def emit(kind, **data):
            line = json.dumps(dict(run=run, type=kind,
                              utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), **data))
            print(line, file=f, flush=True)
            if kind != "request":
                print(line, flush=True)
        emit("start", model=args.model, chat=args.chat, needle=args.needle,
             concurrency=args.concurrency, inputs=args.inputs, output=args.output,
             rounds=args.rounds, budget=args.budget, timeout=args.timeout, allow_stop=args.allow_stop)
        for n in args.inputs:
            for c in args.concurrency:
                total, seconds = [], 0.
                with cf.ThreadPoolExecutor(max_workers=c) as pool:
                    for i in range(args.rounds):
                        batch = []
                        for _ in range(c):
                            if clock() >= deadline:
                                emit("end", status="budget_exhausted")
                                return 3
                            seed = rng.getrandbits(32)
                            batch.append((seed, *prompt(n,seed,tok,args.needle)))
                        times = []
                        barrier = threading.Barrier(c, action=lambda: times.append(clock()))
                        futures = [pool.submit(request,args,*job,barrier,deadline) for job in batch]
                        cf.wait(futures)
                        end = clock()
                        records = [future.result() for future in futures]
                        elapsed = end-times[0]
                        seconds += elapsed
                        total.extend(records)
                        for rec in records:
                            emit("request", input_target=n, concurrency=c, round=i+1, **rec)
                        stats = summarize(records, elapsed)
                        emit("round", input_target=n, concurrency=c, round=i+1, **stats)
                        if stats["errors"]:
                            failed = True
                            if args.fail_fast:
                                emit("end", status="fail_fast")
                                return 2
                emit("summary", input_target=n, concurrency=c, **summarize(total, seconds))
        emit("end", status="errors" if failed else "ok")
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

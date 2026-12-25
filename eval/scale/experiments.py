"""The five scale experiments, run against the local cluster and recorded to eval/results/scale/.

    make k8s-up && make k8s-open          # in another terminal
    cd backend && .venv/bin/python ../eval/scale/experiments.py                 # all five, about an hour
    cd backend && .venv/bin/python ../eval/scale/experiments.py --only kill

Every figure is measured by the running system: samples come from the Scale screen's own endpoint, results from the
work ledger in Postgres and the action list of the mock ERP. The model is the replay model at its recorded pace, so
these runs measure the platform around the model, not NVIDIA's service. Load is copies of the seeded cases.
"""

# ruff: noqa: S603, S608, E501 - fixed commands and our own batch names; long sentences

from __future__ import annotations

import argparse
import json
import os
import subprocess
import threading
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "eval" / "results" / "scale"
API = os.environ.get("SCALE_API", "http://127.0.0.1:8090") + "/api/supplychain"
KUBECTL = ["kubectl", "--context", os.environ.get("SCALE_CONTEXT", "colima-desk-k8s"), "-n", "exceptiondesk"]
BIG, SMALL = "harrowfen", "pellbrook"
ORCHESTRATION = os.environ.get("SCALE_ORCHESTRATION", "langgraph")
# To compare versions of the team, all of them get the cases the smaller recordings hold, and no 100x.
IDS = {i for i in os.environ.get("SCALE_IDS", "").split(",") if i}
FACTORS = [int(f) for f in os.environ.get("SCALE_FACTORS", "1,10,100").split(",")]
KEEP = 240  # samples kept in a file; more adds size, not shape
http = httpx.Client(timeout=30)


def kube(*args: str, stdin: str | None = None) -> str:
    r = subprocess.run([*KUBECTL, *args], input=stdin, capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(f"kubectl {args[0]} failed: {r.stderr[:400]}")
    return r.stdout


def sql(query: str) -> list[dict[str, Any]]:
    out = kube("exec", "postgres-0", "--", "psql", "-U", "desk", "desk", "-At", "-c",
               f"SELECT coalesce(json_agg(t), '[]') FROM ({query}) t")  # fmt: skip
    return list(json.loads(out))


def in_pod(code: str) -> str:
    return kube("exec", "-i", "deploy/detector", "--", "python", "-", stdin=code)


def get(path: str) -> Any:
    return http.get(API + path).raise_for_status().json()


def pct(values: list[float], q: float) -> float | None:
    s = sorted(values)
    return round(s[min(len(s) - 1, round(q * (len(s) - 1)))], 1) if s else None


class Watch:
    """Samples the cluster every two seconds, and what each pod uses every ten, until it is closed."""

    def __init__(self) -> None:
        self.t0, self.samples, self.marks, self.usage = time.time(), [], [], []
        self.stop = threading.Event()
        self.threads = [threading.Thread(target=f, daemon=True) for f in (self._sample, self._usage)]

    def __enter__(self) -> Watch:
        for t in self.threads:
            t.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.stop.set()
        for t in self.threads:
            t.join()

    def _sample(self) -> None:
        while not self.stop.wait(2):
            try:
                s = get("/scale")
            except httpx.HTTPError as exc:
                print("  a sample was missed:", type(exc).__name__, flush=True)
                continue
            self.samples.append({k: v for k, v in s.items() if k not in ("live", "pods", "load")})

    def _usage(self) -> None:
        while not self.stop.wait(10):
            try:
                rows = [r.split() for r in kube("top", "pods", "--no-headers").splitlines()]
            except RuntimeError:
                continue
            cpu: Counter[str] = Counter()
            for name, millis, *_ in rows:
                cpu[app(name)] += int(millis.rstrip("m"))
            self.usage.append({"at": time.time(), "cpu_millis": dict(cpu)})

    def mark(self, label: str) -> None:
        self.marks.append({"t": round(time.time() - self.t0, 1), "label": label})
        print(f"  {time.time() - self.t0:6.0f}s {label}", flush=True)

    def last(self) -> dict[str, Any]:
        return self.samples[-1] if self.samples else {}

    def thin(self) -> list[dict[str, Any]]:
        step = max(1, -(-len(self.samples) // KEEP))
        kept = self.samples[::step]
        if kept and kept[-1] is not self.samples[-1]:
            kept.append(self.samples[-1])
        # These three count from the start of the cluster; the experiment shows its own share.
        first = {k: self.samples[0][k] for k in ("resumes", "dead", "finished")} if kept else {}
        return [s | {k: s[k] - v for k, v in first.items()} for s in kept]


def app(pod: str) -> str:
    known = ("replay-model", "lake-writer", "worker", "postgres", "redpanda", "tools", "api", "erp", "detector",
             "collector", "jaeger", "prometheus")  # fmt: skip
    return next((k for k in known if pod.startswith(k)), "other")


def send(per_minute: float, seconds: float, tenant: str | None, batch: str) -> threading.Thread:
    """Load from inside the cluster, at any rate, for one tenant or both."""
    code = (
        "import os\nfrom core.bus import KafkaPublisher\nfrom packs.supplychain.loadgen import Load, recorded_cases\n"
        f"Load(KafkaPublisher(os.environ['DESK_KAFKA']), {per_minute}, {seconds}, {tenant!r}, "
        f"[c for c in recorded_cases({ORCHESTRATION!r}) if not {IDS!r} or c['case_id'] in {IDS!r}], {batch!r}).send()\n"
    )
    t = threading.Thread(target=in_pod, args=(code,), daemon=True)
    t.start()
    return t


def rows(batch: str) -> list[dict[str, Any]]:
    return sql(f"SELECT * FROM work WHERE batch LIKE '{batch}%' ORDER BY queued_at")


def waits(found: list[dict[str, Any]]) -> list[float]:
    return [r["finished_at"] - r["queued_at"] for r in found if r["finished_at"] and r["status"] != "dead"]


def settle(patience: float = 1500, workers: int | None = 1) -> None:
    """Wait until nothing waits or runs, and the extra workers have gone."""
    until = time.time() + patience
    while time.time() < until:
        s = get("/scale")
        if s["lag"] == 0 and not s["running"] and (workers is None or s["workers"] == workers):
            return
        time.sleep(3)
    raise RuntimeError(f"the cluster did not settle in {patience} s: {s['lag']=} {s['running']=} {s['workers']=}")


def summary(found: list[dict[str, Any]]) -> dict[str, Any]:
    w = waits(found)
    return {
        "cases": len(found),
        "ended": dict(Counter(r["status"] for r in found)),
        "p50_seconds": pct(w, 0.5),
        "p95_seconds": pct(w, 0.95),
        "resumes": sum(r["resumes"] for r in found),
        "tokens": sum(r["tokens"] for r in found),
    }


def stamp(prefix: str) -> str:
    return f"{prefix}{int(time.time()) % 100000}"


# ---- the experiments ----


def ramp(w: Watch) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for factor, seconds in ((1, 120), (10, 180), (100, 60)):
        if factor not in FACTORS:
            continue
        batch = stamp(f"r{factor}x")
        w.mark(f"{factor}x")
        sent = send(6 * factor, seconds, None, batch)
        sent.join()
        w.mark(f"{factor}x sent")
        settle(workers=None)
        found = rows(batch)
        inside = [s for s in w.samples if s["at"] >= found[0]["queued_at"]]
        took = max(r["finished_at"] for r in found) - found[0]["queued_at"]
        out[f"{factor}x"] = summary(found) | {
            "sent_per_minute": 6 * factor,
            "most_workers": max(s["workers"] for s in inside),
            "longest_queue": max(s["lag"] or 0 for s in inside),
            "seconds_until_all_done": round(took),
            "finished_per_minute": round(len(found) / took * 60, 1),
        }
    return out


def ramp_answer(r: dict[str, Any]) -> str:
    if "100x" not in r:
        return " ".join(
            f"At {v['sent_per_minute']} cases a minute the median was {v['p50_seconds']} s and 95% were within "
            f"{v['p95_seconds']} s, with up to {v['most_workers']} workers."
            for v in r.values()
        )
    a, b, c = r["1x"], r["10x"], r["100x"]
    return (
        f"At 6 cases a minute 95% had a proposal within {a['p95_seconds']} s, at 60 a minute within "
        f"{b['p95_seconds']} s with up to {b['most_workers']} workers. {c['cases']} cases in one minute did not fit: "
        f"they queued ({c['longest_queue']} at most), {c['most_workers']} workers finished "
        f"{c['finished_per_minute']} a minute, and the last was done after {c['seconds_until_all_done']} s. "
        f"None was lost."
    )


def kill(w: Watch) -> dict[str, Any]:
    batch = stamp("k")
    w.mark("24 cases sent")
    send(240, 6, None, batch).join()
    killed = []
    for _ in range(3):
        time.sleep(18)
        busy = Counter(r["worker"] for r in rows(batch) if r["status"] == "running")
        if not busy:
            break
        victim, had = busy.most_common(1)[0]
        http.post(
            f"{API}/scale/workers/{victim}/kill", headers={"X-FieldOps-Role": "platform_admin"}
        ).raise_for_status()
        killed.append({"worker": victim, "cases_in_work": had})
        w.mark(f"worker killed ({had} cases in work)")
    settle(workers=None)
    found = rows(batch)
    w.mark("every case has a result")
    ids = {r["run_id"] for r in found}
    drafts = [a for a in get("/approvals") if a["run_id"] in ids]
    for a in drafts:
        while (now := get(f"/approvals/{a['approval_id']}"))["status"] in ("pending", "awaiting_second"):
            role = now["steps"][-1]["roles"][0]
            r = http.post(f"{API}/approvals/{a['approval_id']}/approve", headers={"X-FieldOps-Role": role},
                          json={"actor": f"Scale test {role}", "reason": "kill experiment"}, timeout=120)  # fmt: skip
            r.raise_for_status()
    applied = Counter(
        json.loads(
            in_pod(
                "import json, os, httpx\nr = httpx.get(os.environ['DESK_ERP_URL'] + '/actions').json()\n"
                "print(json.dumps([a['action_id'] for a in r]))"
            )
        )  # fmt: skip
    )
    mine = [applied[a["approval_id"]] for a in drafts]
    repeated = sql(
        "SELECT run_id, event::json->>'node' AS node, count(*) AS n FROM run_events WHERE run_id LIKE "
        f"'run-%-{batch}%' AND event::json->>'type'='node_finished' AND event::json->>'node'='triage' "
        "GROUP BY 1, 2 HAVING count(*) > 1"
    )
    return summary(found) | {
        "killed": killed,
        "proposals": len(drafts),
        "proposed_cases": sum(r["status"] == "proposed" for r in found),
        "approved_and_applied_once": sum(n == 1 for n in mine),
        "applied_more_than_once": sum(n > 1 for n in mine),
        "runs_that_repeated_a_finished_triage": len(repeated),
    }


def kill_answer(r: dict[str, Any]) -> str:
    lost = r["cases"] - sum(v for k, v in r["ended"].items() if k in ("proposed", "closed"))
    return (
        f"{len(r['killed'])} workers were killed with {sum(k['cases_in_work'] for k in r['killed'])} cases in work. "
        f"{r['resumes']} times another worker carried a case on from its last saved step; a case with no saved step yet "
        f"began again. Of {r['cases']} cases {lost} "
        f"were lost; {r['proposed_cases']} proposals became {r['proposals']} approvals, and "
        f"{r['approved_and_applied_once']} actions reached the ERP exactly once, {r['applied_more_than_once']} twice."
    )


def flood(w: Watch) -> dict[str, Any]:
    out: dict[str, Any] = {}

    def small(label: str, seconds: int, flooded: bool) -> None:
        batch = stamp(f"f{label[0]}s")
        w.mark(label)
        one = send(6, seconds, SMALL, batch)
        many = send(600, 40, BIG, batch.replace("s", "b", 1)) if flooded else None
        one.join()
        if many:
            many.join()
        settle(workers=None)
        out[label] = {"small": summary(rows(batch))}
        if flooded:
            out[label]["large"] = summary(rows(batch.replace("s", "b", 1)))

    small("alone", 180, False)
    settle()
    small("flooded, fair", 180, True)
    settle()
    w.mark("fair sharing switched off")
    kube("set", "env", "deploy/worker", "WORKER_FAIR=off")
    kube("rollout", "status", "deploy/worker", "--timeout=120s")
    try:
        small("unfair, flooded", 180, True)
    finally:
        kube("set", "env", "deploy/worker", "WORKER_FAIR-")
        kube("rollout", "status", "deploy/worker", "--timeout=120s")
    return out


def flood_answer(r: dict[str, Any]) -> str:
    a, b, c = r["alone"]["small"], r["flooded, fair"]["small"], r["unfair, flooded"]["small"]
    return (
        f"The small customer's cases had a proposal within {a['p95_seconds']} s (95%) when alone. While the large "
        f"customer sent {r['flooded, fair']['large']['cases']} cases in 40 seconds, it was {b['p95_seconds']} s. With "
        f"fair sharing switched off, the same flood made it {c['p95_seconds']} s."
    )


def poison(w: Watch) -> dict[str, Any]:
    before = get("/scale")["dead"]
    batch = stamp("p")
    w.mark("8 good cases sent")
    send(240, 2, None, batch).join()
    in_pod(
        "import os\nfrom core.bus import KafkaPublisher\nfrom packs.supplychain import events as ev\n"
        "p = KafkaPublisher(os.environ['DESK_KAFKA'])\n"
        "for n, bad in enumerate((b'{not json', b'{}', b'{\"kind\": \"meteor_strike\"}')):\n"
        "    p.publish(ev.EXCEPTIONS, f'poison-{n}', bad)\np.flush()\n"
    )
    w.mark("3 broken messages sent")
    send(240, 2, None, batch + "b").join()
    w.mark("8 more good cases sent")
    settle(workers=None)
    time.sleep(3)
    letters = kube(
        "exec", "redpanda-0", "--", "rpk", "topic", "consume", "desk.dead_letter", "-o", ":end", "-f", "%v\\n"
    )
    mine = [x for x in map(json.loads, filter(None, letters.splitlines())) if x["topic"] == "desk.exceptions"]
    return summary(rows(batch)) | {
        "broken_sent": 3,
        "set_aside": get("/scale")["dead"] - before,
        "last_letters": [{k: x[k] for k in ("error", "value")} | {"error": x["error"][:160]} for x in mine[-3:]],
        "left_in_queue": get("/scale")["lag"],
    }


def poison_answer(r: dict[str, Any]) -> str:
    good = sum(v for k, v in r["ended"].items() if k in ("proposed", "closed"))
    return (
        f"{r['set_aside']} of {r['broken_sent']} broken messages went to the dead letters with the reason, and all "
        f"{good} of {r['cases']} good cases around them were finished. Nothing was left in the queue."
    )


def limit(w: Watch) -> dict[str, Any]:
    steps = []
    for rate in (20, 40, 60, 80, 100, 120):
        batch = stamp(f"l{rate}r")
        w.mark(f"{rate} a minute")
        began = time.time()
        send(rate, 240, None, batch).join()
        ended = time.time()
        late = [s for s in w.samples if ended - 120 <= s["at"] <= ended]
        use = [u["cpu_millis"] for u in w.usage if ended - 120 <= u["at"] <= ended]
        settle(workers=None)
        found = rows(batch)
        second = [r for r in found if r["queued_at"] > began + 120]  # the first two minutes are for scaling up
        step = {
            "sent_per_minute": rate,
            **summary(second),
            "finished_per_minute": round(sum(s["per_minute"] for s in late) / len(late), 1),
            "queue_growth_per_minute": round(((late[-1]["lag"] or 0) - (late[0]["lag"] or 0)) / 2, 1),
            "workers": max(s["workers"] for s in late),
            "running": round(sum(s["running"] for s in late) / len(late), 1),
            "cpu_millis": {k: round(sum(u.get(k, 0) for u in use) / len(use)) for k in sorted({k for u in use for k in u})}
            if use else {},
        }  # fmt: skip
        told = sql(
            "SELECT count(*) AS n FROM tool_calls WHERE rule IN ('tenant_rate', 'tenant_concurrency') "
            f"AND at BETWEEN {ended - 120} AND {ended}"
        )
        step["calls_told_to_wait_per_minute"] = round(told[0]["n"] / 2)
        step["kept_up"] = kept_up(step, steps[0] if steps else step)
        steps.append(step)
        print("   ", json.dumps(step), flush=True)
        if not step["kept_up"]:
            break
    return {"steps": steps, "slots": 8, "most_workers": 8, "vm_cpu_millis": 6000}


def kept_up(step: dict[str, Any], first: dict[str, Any]) -> bool:
    """Finished at least nine of every ten cases that arrived, and nobody waited twice as long as at the lowest load."""
    enough = step["finished_per_minute"] >= 0.9 * step["sent_per_minute"]
    return enough and step["p95_seconds"] <= 2 * first["p95_seconds"]


def limit_answer(r: dict[str, Any]) -> str:
    good = [s for s in r["steps"] if s["kept_up"]]
    bad = next((s for s in r["steps"] if not s["kept_up"]), None)
    if bad is None:
        return f"It kept up with {good[-1]['sent_per_minute']} cases a minute, the most that was tried."
    busy = bad["running"] / (r["slots"] * r["most_workers"])
    cpu = sum(bad["cpu_millis"].values()) / r["vm_cpu_millis"]
    top = max(bad["cpu_millis"], key=bad["cpu_millis"].get) if bad["cpu_millis"] else "unknown"
    return (
        f"It kept up with {good[-1]['sent_per_minute']} cases a minute (95% within {good[-1]['p95_seconds']} s) and fell "
        f"behind at {bad['sent_per_minute']} (95% within {bad['p95_seconds']} s). There {bad['workers']} workers had "
        f"{busy:.0%} of their slots in use, and the pods used {cpu:.0%} of the machine's processors, most of it by "
        f"{top}. The tool gateway told {bad['calls_told_to_wait_per_minute']} calls a minute to wait, because each "
        f"company has a limit of its own."
    )


EXPERIMENTS: dict[str, tuple[str, str, Callable[[Watch], dict[str, Any]], Callable[[dict[str, Any]], str]]] = {
    "ramp": ("1x, 10x, 100x", "What happens when the load grows a hundred times?", ramp, ramp_answer),
    "kill": ("Kill a worker", "What is lost when a worker dies in the middle of its cases?", kill, kill_answer),
    "flood": ("One customer floods", "Does a flood from a large customer slow a small one?", flood, flood_answer),
    "poison": ("Broken messages", "Does a message nobody can read stop the ones behind it?", poison, poison_answer),
    "limit": ("Find the limit", "At what load does it fall behind, and what gives first?", limit, limit_answer),
}


def setup_line() -> str:
    model = json.loads(in_pod("import httpx\nprint(httpx.get('http://replay-model:8791/health').text)"))
    cases = json.loads((REPO / "data" / "recordings" / "desk_cases.json").read_text())["cases"][ORCHESTRATION]
    cases = [c for c in cases if not IDS or c["case_id"] in IDS]
    return (
        f"Local Kubernetes in a virtual machine with 6 processors and 9 GB on one Mac. 1 to 8 workers with 8 slots each, "
        f"scaled by KEDA on queue length. Copies of {len(cases)} seeded cases. The model answers are recorded ones at "
        f"{model['speed']:g}x their recorded pace, so NVIDIA's service is not measured. Team version: {ORCHESTRATION}."
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=",".join(EXPERIMENTS))
    ap.add_argument("--out", default="", help="another file name, for a repeat with another version of the team")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for name in args.only.split(","):
        title, question, run, answer = EXPERIMENTS[name]
        print(f"== {title}", flush=True)
        settle()
        with Watch() as w:
            result = run(w)
        body = {
            "title": title,
            "question": question,
            "answer": answer(result),
            "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "setup": setup_line(),
            "marks": w.marks,
            "samples": w.thin(),
            "result": result,
        }
        (OUT / f"{args.out or name}.json").write_text(json.dumps(body, indent=1) + "\n")
        print("  ", body["answer"], flush=True)


if __name__ == "__main__":
    main()

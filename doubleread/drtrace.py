"""Agentic traces for DoubleRead (and any tool-using composer).

A trace is the complete record of ONE run: brief -> every message -> every tool call (name, args, result,
state before/after) -> submit -> code checks -> decode -> grade. One JSON object per run, one line in traces.jsonl,
readable by the eval-notebook review tool (eval = "doubleread-agent") and by trace_viewer.html.

Evaluation follows the agentic-eval recipe:
  * end-to-end success  (did the run submit a scene that passes the final grader?)
  * step-level diagnostics: every tool call gets separate code assertions for tool name, arguments,
    result, and resulting state (plus design checks on what was rendered)
  * transition failure matrix: for each run's FIRST failed step, which step came before it -> which step failed
  * failure test cases: scripted agents that break one rule each, to prove the checks fire

The toolset is described by TOOLSETS (tool -> class "build" | "evaluate" | "terminal" + JSON schema), so the
same schema covers the staged render/submit agent and the shapekit build/evaluate tools.
"""
from __future__ import annotations

import copy
import json
from collections import Counter, defaultdict

import drlib

SCHEMA_VERSION = "agent-trace/1"

# --------------------------------------------------------------------------- toolsets

TOOLSETS = {
    # v4_staged / v4r_replacement: render both builds and evaluates (it returns picture + analysis)
    "staged": {t["name"]: {"class": {"render": "build+evaluate", "submit": "terminal"}[t["name"]], "schema": t["input_schema"]}
               for t in drlib.STAGED_TOOLS},
}


def register_toolset(name: str, tools: list[dict], classes: dict[str, str]):
    """Add another toolset (e.g. shapekit: pen/prim/... = build, look = evaluate, done = terminal)."""
    TOOLSETS[name] = {t["name"]: {"class": classes.get(t["name"], "build"), "schema": t.get("input_schema", {})} for t in tools}


# --------------------------------------------------------------------------- argument checks (tiny JSON-schema subset)

_TYPES = {"string": str, "array": list, "object": dict, "number": (int, float), "integer": int, "boolean": bool}


def schema_errors(args, schema) -> list[str]:
    if not isinstance(args, dict):
        return ["arguments are not an object"]
    errs = [f"missing required '{k}'" for k in schema.get("required", []) if k not in args]
    for k, v in args.items():
        p = schema.get("properties", {}).get(k)
        if p is None:
            errs.append(f"unknown argument '{k}'")
            continue
        t = _TYPES.get(p.get("type"))
        if t and not isinstance(v, t):
            errs.append(f"'{k}' should be {p['type']}")
        elif "enum" in p and v not in p["enum"]:
            errs.append(f"'{k}'={v!r} not in {p['enum']}")
    return errs


def chk(name: str, ok, detail: str = "", group: str = "") -> dict:
    """ok: True / False / None (None = not applicable or pending)."""
    return {"name": name, "group": group, "pass": ok, "detail": detail}


# --------------------------------------------------------------------------- recorder

def _snap(state: dict) -> dict:
    return {"renders": state["renders"], "max_renders": state["max_renders"],
            "thumbnails": len(state["thumbnails"]), "masses": len(state["masses"]), "develop": len(state["develop"]),
            "stage": "develop" if state["develop"] else "masses" if state["masses"] else "thumbnails" if state["thumbnails"] else "start"}


class Recorder:
    """Runs (or replays) a staged composer and records every step with its checks."""

    def __init__(self, trace_id: str, brief_id: str, brief: str, *, model: str, condition: str, experiment: str,
                 toolset: str = "staged", max_renders: int = 8, system_version: str = "v4r_replacement", note: str = "",
                 system_text: str | None = None):
        self.state = {"renders": 0, "max_renders": max_renders, "thumbnails": [], "masses": [], "develop": [], "log": []}
        self.toolset = toolset
        self.final, self.why = None, ""
        self.steps: list[dict] = []
        self.t = {"schema": SCHEMA_VERSION, "id": trace_id, "eval": "doubleread-agent", "model": model,
                  "condition": condition, "experiment": experiment,
                  "summary": brief, "input": {"brief_id": brief_id, "brief": brief, "system_prompt": system_version,
                                              "toolset": toolset, "tools": sorted(TOOLSETS[toolset]),
                                              "budget": {"max_renders": max_renders}, "note": note},
                  "steps": self.steps}
        self.message("system", system_text if system_text is not None else drlib.STAGED_SYSTEM + drlib.STAGED_VERSIONS.get(system_version, ""))
        user_t = drlib.STAGED_USER if system_version == "v4_staged" else drlib.REPLACE_USER  # log the user prompt the composer actually got
        self.message("user", user_t.format(brief=brief))

    # ---- messages
    def message(self, role: str, text: str):
        self.steps.append({"i": len(self.steps), "kind": "message", "role": role, "text": text})

    # ---- tool calls
    def call(self, tool: str, args: dict, call_id: str | None = None) -> dict:
        tools = TOOLSETS[self.toolset]
        before = _snap(self.state)
        step = {"i": len(self.steps), "kind": "tool_call", "id": call_id or f"call_{len(self.steps)}", "tool": tool,
                "class": tools.get(tool, {}).get("class"), "args": copy.deepcopy(args), "state_before": before}
        checks = [chk("tool_known", tool in tools, f"'{tool}' is {'in' if tool in tools else 'NOT in'} the toolset", "tool")]
        arg_errs = schema_errors(args, tools[tool]["schema"]) if tool in tools else ["unknown tool"]
        checks.append(chk("args_valid", not arg_errs, "; ".join(arg_errs) or "matches schema", "args"))
        result = {"ok": False, "text": "", "analysis": []}
        if tool == "render" and not arg_errs:
            stage, scenes = args["stage"], args["scenes"]
            rule_errs = drlib.stage_errors(stage, scenes, self.state)
            checks.append(chk("stage_rules", not rule_errs, "; ".join(rule_errs) or f"{stage} allowed here", "args"))
            over = self.state["renders"] >= self.state["max_renders"]
            checks.append(chk("within_budget", not over, f"{before['renders']}/{before['max_renders']} renders used", "args"))
            try:
                content = drlib.run_render_tool(stage, scenes, self.state)
            except Exception as e:
                content = [{"type": "text", "text": f"Render failed: {e}"}]
            text = "\n".join(c["text"] for c in content if c["type"] == "text")
            got_image = any(c["type"] == "image" for c in content)
            result = {"ok": got_image, "text": text, "image": "re-render args.scenes" if got_image else None}
            checks.append(chk("result_ok", got_image, "picture + analysis returned" if got_image else text[:160], "result"))
            after = _snap(self.state)
            key = {"thumbnails": "thumbnails", "masses": "masses", "develop": "develop"}.get(stage)
            if got_image:
                grew = after[key] > before[key] and after["renders"] == before["renders"] + 1
                checks.append(chk("state_advanced", grew, f"{key}: {before[key]}->{after[key]}, renders {before['renders']}->{after['renders']}", "state"))
            else:
                same = after == before
                checks.append(chk("state_unchanged_on_reject", same, "rejected call left state as it was" if same else "state changed on a rejected call", "state"))
            if got_image:
                checks += self._design_checks(stage, scenes)
            step["state_after"] = after
        elif tool == "submit" and not arg_errs:
            sc = args["scene"]
            missing = [k for k in ("intention", "concepts", "pivot", "canvas", "background", "layers") if k not in sc]
            checks.append(chk("scene_complete", not missing, "missing " + ", ".join(missing) if missing else "all fields present", "args"))
            ids = {L.get("id") for L in sc.get("layers", [])}
            for L in sc.get("layers", []):
                if L.get("kind") == "solids":
                    ids |= {o.get("id") for o in L.get("objects", [])}
            piv_missing = [p for p in sc.get("pivot", []) if p not in ids]
            checks.append(chk("pivot_ids_exist", bool(sc.get("pivot")) and not piv_missing,
                              "pivot ids: " + (", ".join(piv_missing) + " not found" if piv_missing else ", ".join(sc.get("pivot", []))), "args"))
            looked = any(_same_scene(sc, s) for s in self.state["develop"] + self.state["masses"])
            checks.append(chk("submitted_what_it_saw", looked, "final scene was rendered at masses/develop first" if looked else "final scene was never rendered", "state"))
            checks.append(chk("went_through_stages", before["stage"] == "develop", f"last stage reached: {before['stage']}", "state"))
            self.final, self.why = sc, args.get("why", "")
            result = {"ok": True, "text": "Submitted."}
            step["state_after"] = {**before, "stage": "submitted"}
        else:
            result = {"ok": False, "text": "Not executed: " + "; ".join(arg_errs)}
            step["state_after"] = before
        step["result"], step["checks"] = result, checks
        step["pass"] = all(c["pass"] is not False for c in checks if c["group"] != "design")
        self.steps.append(step)
        return step

    def _design_checks(self, stage: str, scenes: list) -> list[dict]:
        """Soft checks on WHAT was drawn (reported, not counted as a step failure)."""
        if stage == "thumbnails":
            rs = drlib.render_many(scenes)
            sim = drlib.thumbnail_diversity(rs)
            ideas = [s for s in scenes if all(w in (s.get("idea") or "").lower() for w in ("shown", "absent"))]
            return [chk("thumbnails_distinct", not sim, f"similar pairs {sim}" if sim else "no two layouts alike", "design"),
                    chk("ideas_name_shown_and_absent", len(ideas) == len(scenes), f"{len(ideas)}/{len(scenes)} ideas state shown + absent thing", "design")]
        s = scenes[0]
        full, abl = drlib.render_many([s, drlib.drop_pivot(s, s.get("pivot", []))])
        a, flags = drlib.analyze(s, full), drlib.checks(s, full, abl)["flags"]
        hidden = [l.split(":")[0] for l in drlib.layer_report(s, full) if "NOT VISIBLE" in l]
        return [chk("no_flags", not flags, ", ".join(flags) or "none", "design"),
                chk("hot_spot_on_pivot", a["hot_spot_on_pivot"], f"hot spot at {a['hot_spot']}", "design"),
                chk("all_layers_visible", not hidden, "hidden: " + ", ".join(hidden) if hidden else "every layer shows", "design")]

    # ---- after the agent stops: grading steps
    def finish(self, decode: dict | None = None, ablate_decode: dict | None = None) -> dict:
        sc = self.final
        if sc is None:
            self.steps.append({"i": len(self.steps), "kind": "eval", "name": "grade", "pass": False,
                               "checks": [chk("submitted", False, "run ended without submit", "e2e")]})
        else:
            full, abl = drlib.render_many([sc, drlib.drop_pivot(sc, sc.get("pivot", []))])
            flags = drlib.checks(sc, full, abl)["flags"]
            self.steps.append({"i": len(self.steps), "kind": "eval", "name": "code_checks", "pass": not flags,
                               "checks": [chk("no_flags", not flags, ", ".join(flags) or "none", "e2e")]})
            if (decode or {}).get("mode") == "replacement" or sc.get("replacement"):
                d_ans = (decode or {}).get("answers") or {}
                a_ans = (ablate_decode or {}).get("answers") or {}
                names = [("shown_read", d_ans, "A is the object the decoder sees drawn"),
                         ("absent_not_drawn", d_ans, "the decoder does not see B drawn (not a fusion/juxtaposition)"),
                         ("absent_inferred", d_ans, "the setting's slot makes the decoder name B"),
                         ("shown_gone", a_ans, "with A removed, A is no longer seen"),
                         ("slot_kept", a_ans, "with A removed, the empty slot still implies B")]
                cks = [chk(n, src.get(n) if src else None, ("pending: needs a decoder key" if not src else f"{why}; picks {((decode if src is d_ans else ablate_decode) or {}).get('picks')}"), "e2e")
                       for n, src, why in names]
                vals = [c["pass"] for c in cks]
                both = False if False in vals else (None if None in vals else True)
                self.steps.append({"i": len(self.steps), "kind": "eval", "name": "blind_decode", "pass": both,
                                   "result": {"decode": decode, "ablate_decode": ablate_decode}, "checks": cks})
                decode_done = True
            else:
                decode_done = False
        if sc is not None and not decode_done:
            dec_ok = None if decode is None else all(decode["answers"].values())
            abl_breaks = None if ablate_decode is None else not all(ablate_decode["answers"].values())
            both = False if (dec_ok is False or abl_breaks is False) else (None if dec_ok is None or abl_breaks is None else True)
            self.steps.append({"i": len(self.steps), "kind": "eval", "name": "blind_decode", "pass": both,
                               "result": {"decode": decode, "ablate_decode": ablate_decode},
                               "checks": [chk("both_readings_decoded", dec_ok, "pending: needs ANTHROPIC_API_KEY" if decode is None else str(decode["answers"]), "e2e"),
                                          chk("pivot_removal_breaks_a_reading", abl_breaks, "pending" if ablate_decode is None else str(ablate_decode["answers"]), "e2e")]})
        self.t["output"] = {"spec": {k: sc[k] for k in ("canvas", "background", "layers")} if sc else None,
                            "pivot": (sc or {}).get("pivot", []), "intention": (sc or {}).get("intention"),
                            "concepts": (sc or {}).get("concepts", []), "why": self.why,
                            **({k: sc.get(k) for k in ("shown", "absent", "slot", "context")} if (sc or {}).get("replacement") else {}),
                            "decode": decode, "ablate_decode": ablate_decode}
        self.t["input"]["concepts"] = (sc or {}).get("concepts", [])
        self.t["grader"] = summarize(self.t)
        calls = [s for s in self.steps if s["kind"] == "tool_call"]
        self.t["meta"] = {"n_steps": len(self.steps), "n_tool_calls": len(calls), "renders": self.state["renders"],
                          "failed_calls": sum(not s["pass"] for s in calls), "submitted": sc is not None}
        return self.t


def _same_scene(a: dict, b: dict) -> bool:
    k = ("canvas", "background", "layers")
    return all(a.get(x) == b.get(x) for x in k)


# --------------------------------------------------------------------------- grading summaries

def step_label(s: dict) -> str:
    if s["kind"] == "tool_call":
        return f"{s['tool']}:{s['args'].get('stage')}" if s["tool"] == "render" and isinstance(s.get("args"), dict) and s["args"].get("stage") else s["tool"]
    if s["kind"] == "eval":
        return s["name"]
    return s["role"]


def summarize(t: dict) -> dict:
    """End-to-end result + step-level counts + the first failure and what came right before it."""
    calls = [s for s in t["steps"] if s["kind"] in ("tool_call", "eval")]
    first = next((s for s in calls if s["pass"] is False), None)
    prev = None
    if first is not None:
        earlier = [s for s in calls if s["i"] < first["i"]]
        prev = step_label(earlier[-1]) if earlier else "start"
    by_check = Counter()
    for s in calls:
        for c in s.get("checks", []):
            by_check[(c["name"], c["pass"])] += 1
    evals = {s["name"]: s["pass"] for s in t["steps"] if s["kind"] == "eval"}
    e2e = False if any(v is False for v in evals.values()) else (None if any(v is None for v in evals.values()) else True)
    return {"pass": e2e,
            "score": {"end_to_end": e2e, "steps_passed": sum(s["pass"] is True for s in calls if s["kind"] == "tool_call"),
                      "steps_failed": sum(s["pass"] is False for s in calls if s["kind"] == "tool_call"),
                      "design_warnings": sum(c["pass"] is False for s in calls for c in s.get("checks", []) if c["group"] == "design")},
            "first_failure": None if first is None else {
                "step": first["i"], "at": step_label(first), "after": prev,
                "checks": [c["name"] for c in first.get("checks", []) if c["pass"] is False]},
            "detail": "end-to-end pending blind decode" if e2e is None else ("passed" if e2e else "failed")}


def transition_matrix(traces: list[dict]) -> dict:
    """rows = step before the first failure, cols = step that failed (with failing check). Counts runs."""
    m = defaultdict(Counter)
    for t in traces:
        f = t["grader"].get("first_failure")
        if f:
            m[f["after"]][f"{f['at']} [{', '.join(f['checks'])}]"] += 1
    rows = sorted(m)
    cols = sorted({c for r in m.values() for c in r})
    return {"rows": rows, "cols": cols, "counts": [[m[r][c] for c in cols] for r in rows]}


# --------------------------------------------------------------------------- replay a cached API run (compose_staged record)

def from_staged_record(rec: dict, trace_id: str, brief_id: str, brief: str, *, model: str = drlib.COMPOSER,
                       experiment: str = "v4r_replacement", system_version: str = "v4r_replacement", max_renders: int = 8,
                       decode: dict | None = None, ablate_decode: dict | None = None, meta: dict | None = None) -> dict:
    """Rebuild a full trace from runs/cache/run_<key>.json: rendering is deterministic, so replaying the tool_use
    blocks reproduces every tool result, state and check."""
    R = Recorder(trace_id, brief_id, brief, model=model, condition=system_version, experiment=experiment,
                 max_renders=max_renders, system_version=system_version)
    for turn in rec.get("transcript", []):
        for b in turn:
            if b.get("type") == "thinking" and (b.get("thinking") or "").strip():
                R.message("reasoning", b["thinking"])
            elif b.get("type") == "text" and b.get("text", "").strip():
                R.message("assistant", b["text"])
            elif b.get("type") == "tool_use":
                R.call(b["name"], b.get("input", {}), b.get("id"))
    t = R.finish(decode, ablate_decode)
    t["meta"].update({"usage": rec.get("usage"), **(meta or {})})
    return t


# --------------------------------------------------------------------------- v4k_kit: shape-kit tools (build vs evaluate)

def _kit_toolset():
    import drkitstaged as kst
    return {t["name"]: {"class": kst.TOOL_CLASS[t["name"]], "schema": t["input_schema"]} for t in kst.KIT_TOOLS}


class KitRecorder(Recorder):
    """Same trace schema, for the kit composer: every build/evaluate call is a step with its own checks.
    Extra code assertions: evaluate tools must not change the canvas; build tools must change it."""

    def __init__(self, trace_id: str, brief_id: str, brief: str, **kw):
        import drkitstaged as kst
        TOOLSETS.setdefault("kit", _kit_toolset())
        kw.setdefault("system_version", "v4k_kit")
        kw.setdefault("system_text", kst.KIT_SYSTEM + drlib.REPLACEMENT_DEF)
        super().__init__(trace_id, brief_id, brief, toolset="kit", **kw)
        self.sk = kst.StagedKit(legacy_submit=True)
        self.t["input"]["budget"] = {"look_per_canvas": self.sk.look_budget}

    def _fingerprint(self):
        k = self.sk.kit()
        return None if k is None else json.dumps([k.history, k.paint], default=str)

    def call(self, tool: str, args: dict, call_id: str | None = None) -> dict:
        import drkitstaged as kst
        tools = TOOLSETS["kit"]
        before, fp0, active0 = self.sk.snapshot(), self._fingerprint(), self.sk.active
        cls = tools.get(tool, {}).get("class")
        step = {"i": len(self.steps), "kind": "tool_call", "id": call_id or f"call_{len(self.steps)}", "tool": tool,
                "class": cls, "args": copy.deepcopy(args), "state_before": before}
        checks = [chk("tool_known", tool in tools, f"'{tool}' is {'in' if tool in tools else 'NOT in'} the toolset", "tool")]
        arg_errs = schema_errors(args, tools[tool]["schema"]) if tool in tools else ["unknown tool"]
        checks.append(chk("args_valid", not arg_errs, "; ".join(arg_errs) or "matches schema", "args"))
        if arg_errs:
            step.update(result={"ok": False, "text": "Not executed: " + "; ".join(arg_errs)}, state_after=before, checks=checks, pass_=False)
        else:
            content = self.sk.call(tool, args)
            text = kst.text_of(content)
            gate = text.startswith("Not allowed")
            err = kst.is_error(text)
            checks.append(chk("stage_rules", not gate, text[:160] if gate else "allowed here", "args"))
            checks.append(chk("result_ok", not err, text[:160] if err else ("picture + text" if any(c["type"] == "image" for c in content) else "text"), "result"))
            after, fp1 = self.sk.snapshot(), self._fingerprint()
            if cls == "evaluate":
                checks.append(chk("evaluate_is_read_only", fp0 == fp1 and active0 == self.sk.active, "canvas unchanged" if fp0 == fp1 else "EVALUATE TOOL CHANGED THE CANVAS", "state"))
            elif tool == "canvas" and not err:
                checks.append(chk("state_advanced", self.sk.active == args.get("id"), f"active canvas {active0} -> {self.sk.active}", "state"))
            elif cls == "build" and not err:
                checks.append(chk("state_advanced", fp0 != fp1, f"history {before['history']}->{after['history']}, painted {before['painted']}->{after['painted']}", "state"))
            elif err:
                checks.append(chk("state_unchanged_on_reject", fp0 == fp1 and active0 == self.sk.active, "rejected call left state as it was", "state"))
            if tool == "submit" and not err:
                sc = self.sk.final
                ids = {L["id"] for L in sc["layers"]}
                miss = [p for p in sc.get("pivot", []) if p not in ids]
                checks.append(chk("pivot_ids_exist", bool(sc.get("pivot")) and not miss, "missing: " + ", ".join(miss) if miss else ", ".join(sc.get("pivot", [])), "args"))
                checks.append(chk("went_through_stages", before["stage"] == "develop", f"last stage reached: {before['stage']}", "state"))
                if sc.get("replacement"):
                    checks.append(chk("replacement_declared", bool(sc.get("shown") and sc.get("absent") and sc.get("slot") and sc.get("context")),
                                      f"A={sc.get('shown')!r} in the slot of B={sc.get('absent')!r} ({sc.get('slot')}); setting pieces {sc.get('context')}", "args"))
                self.final, self.why = sc, self.sk.why
            if tool == "pivot_test" and not err:
                checks += self._design_checks("develop", [{**self.sk.scene(pivot=args.get("pivot")), "concepts": ["A", "B"]}])[:2]  # concepts come at submit
            step["result"] = {"ok": not err, "text": text, "image": "re-render scene_after" if any(c["type"] == "image" for c in content) else None}
            step["state_after"] = after
            if tool == "contact_sheet" and not err:
                step["scenes"] = [self.sk.scene(i) for i, c in self.sk.canvases.items() if c["stage"] == "thumbnails"]
            elif not err and (cls == "build" or tool in ("look", "pivot_test", "stamp", "select")):
                step["scene_after"] = self.sk.scene(pivot=args.get("pivot") if tool == "pivot_test" else None)
            step["checks"] = checks
        step["checks"] = checks
        step["pass"] = all(c["pass"] is not False for c in checks if c["group"] != "design")
        step.pop("pass_", None)
        self.steps.append(step)
        return step

    def finish(self, decode=None, ablate_decode=None) -> dict:
        self.state = {"renders": sum(1 for s in self.steps if s.get("tool") in ("look", "pivot_test", "contact_sheet", "stamp", "select"))}
        t = super().finish(decode, ablate_decode)
        calls = [s for s in self.steps if s["kind"] == "tool_call"]
        t["meta"].update({"build_calls": sum(s["class"] == "build" for s in calls), "evaluate_calls": sum(s["class"] == "evaluate" for s in calls),
                          "canvases": {s: sum(c["stage"] == s for c in self.sk.canvases.values()) for s in ("thumbnails", "masses", "develop")}})
        return t


def from_kit_record(rec: dict, trace_id: str, brief_id: str, brief: str, *, model: str = drlib.COMPOSER, experiment: str = "v4k_kit",
                    decode: dict | None = None, ablate_decode: dict | None = None, meta: dict | None = None) -> dict:
    R = KitRecorder(trace_id, brief_id, brief, model=model, condition="v4k_kit", experiment=experiment)
    for turn in rec.get("transcript", []):
        for b in turn:
            if b.get("type") == "thinking" and (b.get("thinking") or "").strip():
                R.message("reasoning", b["thinking"])
            elif b.get("type") == "text" and b.get("text", "").strip():
                R.message("assistant", b["text"])
            elif b.get("type") == "tool_use":
                R.call(b["name"], b.get("input", {}), b.get("id"))
    t = R.finish(decode, ablate_decode)
    t["meta"].update({"usage": rec.get("usage"), **(meta or {})})
    return t

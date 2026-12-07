"""Replay a fixed MiniBiz action plan while varying locator resolution only."""

from app.mutations import opaque_id
from dom_snapshot.capture import capture
from healing.descriptor import build_descriptor
from healing.heal import heal
from llm.client import CallScope, LLMError
from llm.fallback import resolve
from w6.run_heal import POLICY
from w7.context import runtime_candidates
from w7.contracts import make_request, validate_decision, without_mutation_context
from w7.run_agent import validate_replacement
from w7.target_check import check_found
from w8.fixtures import REFERENCE_SCRIPTS
from w8.harness import TARGET


POLICIES = {
    "frozen": {"min_margin": POLICY["min_margin"], "use_order": POLICY["use_order"], "stale_retries": 0},
    "candidate": {"min_margin": 0.06, "use_order": POLICY["use_order"], "stale_retries": 1},
}

PATH = """element => {
    const parts = [];
    for (let node = element; node; node = node.parentElement) {
        let index = 1;
        for (let prev = node.previousElementSibling; prev; prev = prev.previousElementSibling) {
            if (prev.localName === node.localName) index += 1;
        }
        parts.unshift(`${node.localName}[${index}]`);
    }
    return '/' + parts.join('/');
}"""


def request(step, strategy="css", locator=None):
    if step["do"] == "goto":
        return {"action": "navigate", "url": step["url"]}
    return {"action": step["do"], "locator": {"strategy": strategy, "value": locator or step[strategy]},
            **{key: step[key] for key in ("value", "label") if key in step}}


def calibration(reference):
    def produce(session, task):
        for index, step in enumerate(REFERENCE_SCRIPTS[task["id"]]):
            if step["do"] != "goto":
                page = session.page
                locator = page.locator(step["css"])
                _, snapshot = capture(page, f"reference-{index}", task["id"], str(index), {})
                element_id = locator.evaluate("el => 'e' + (Array.from(document.querySelectorAll('*')).indexOf(el) + 1)")
                descriptor = build_descriptor(snapshot, element_id)
                expected = locator.evaluate(TARGET)
                if not expected["id"] and not expected["href"]:
                    raise ValueError("Calibration target has no stable identity")
                reference[index] = {"descriptor": descriptor, "expected": expected}
            session.act(request(step))
    return produce


def oracle(expected, chosen, mutation, seed):
    """Score after selection. The ranker and model never receive the expected identity."""
    if chosen is None or expected["tag"] != chosen["tag"]:
        return False
    if expected["id"]:
        identity = expected["id"]
        if mutation in {"M1", "W5_ID", "W5_COMBINED"}:
            identity = opaque_id(identity, seed)
        return identity == chosen["id"]
    return without_mutation_context(expected["href"]) == without_mutation_context(chosen["href"] or "")


def semantic_locator(page, step, descriptor):
    if step["do"] in {"fill", "select"}:
        locator = page.get_by_label(descriptor["label"] or descriptor["placeholder"], exact=True)
        if locator.count() > 1 and "n" in step:
            locator = locator.nth(step["n"] - 1)
        return locator
    scope = page.get_by_role("row").filter(has_text=step["email"]) if "email" in step else page
    role = "link" if descriptor["tag"] == "a" else "button"
    return scope.get_by_role(role, name=descriptor["text"], exact=True)


def recover(page, task, step, index, descriptor, policy, client, audit):
    for attempt in range(policy["stale_retries"] + 1):
        html, snapshot = capture(page, f"step-{index}", task["id"], str(index), {})
        candidates = runtime_candidates(snapshot)
        result = heal(descriptor, candidates, mode=POLICY["mode"], min_margin=policy["min_margin"],
                      min_score=POLICY["min_score"], use_order=policy["use_order"])
        audit.update(semantic=result, retry=attempt)
        xpath = result["xpath"] if result["status"] == "healed" else None
        if xpath:
            chosen = next(c for c in candidates if c["xpath"] == xpath)
            guard = check_found(descriptor, chosen, task["goal"], page_url=page.url)
            audit["semantic_guard"] = guard
            if guard["likely_wrong"]:
                xpath = None
        if xpath is None and client is not None:
            packet, bindings = make_request(descriptor, candidates, step["do"], result, objective=task["goal"])
            if bindings:
                audit["fallback_requested"] = True
                try:
                    decision = resolve(packet, CallScope(client, max_requests=1))
                except LLMError as exc:
                    audit["failure"] = str(exc)
                    raise
                audit["fallback"] = decision
                xpath = validate_decision(decision, bindings)
                if xpath:
                    chosen = next(c for c in candidates if c["xpath"] == xpath)
                    guard = check_found(descriptor, chosen, task["goal"], page_url=page.url, llm_fallback=True)
                    audit["llm_guard"] = guard
                    if guard["likely_wrong"]:
                        xpath = None
        if xpath is None:
            audit["failure"] = "guard_rejected" if any(audit.get(k, {}).get("likely_wrong") for k in ("semantic_guard", "llm_guard")) else "abstained"
            raise ValueError(audit["failure"])
        try:
            validate_replacement(page, xpath, step["do"], html)
        except ValueError as exc:
            if str(exc).startswith("DOM changed") and attempt < policy["stale_retries"]:
                continue
            audit["failure"] = "replacement_invalid"
            raise
        return xpath


def producer(configuration, reference, policy, client, observations):
    def produce(session, task):
        page = session.page
        for index, step in enumerate(REFERENCE_SCRIPTS[task["id"]]):
            if step["do"] == "goto":
                session.act(request(step))
                continue
            original = reference[index]
            descriptor = original["descriptor"]
            strategy = "xpath" if configuration == "b0-xpath" else "css"
            locator = page.locator(step["css"] if strategy == "css" else "xpath=" + step["xpath"])
            if configuration == "b1":
                locator = semantic_locator(page, step, descriptor)
            count = locator.count()
            audit = {"step": index, "locator_count": count, "recovery_needed": count != 1,
                     "selected_correctly": None, "completed": False, "retry": 0}
            observations.append(audit)
            if count == 1:
                chosen = locator.evaluate(TARGET)
                if (configuration in {"a1", "a2"} and descriptor["href"]
                        and without_mutation_context(descriptor["href"]) != without_mutation_context(chosen["href"] or "")):
                    audit["recovery_needed"] = True
                    audit["destination_rejected"] = True
            if audit["recovery_needed"]:
                if configuration not in {"a1", "a2"}:
                    audit["failure"] = "missing_locator" if count == 0 else "ambiguous_locator"
                    raise ValueError(audit["failure"])
                xpath = recover(page, task, step, index, descriptor, policy, client, audit)
                locator = page.locator("xpath=" + xpath)
            resolved = locator.evaluate(PATH)
            audit["selected_correctly"] = oracle(original["expected"], locator.evaluate(TARGET),
                                                 session.case["mutation"], session.case["mutation_seed"])
            try:
                session.act(request(step, "xpath", resolved), decision=audit)
            except Exception:
                audit["failure"] = "action_failed"
                raise
            audit["completed"] = True
    return produce

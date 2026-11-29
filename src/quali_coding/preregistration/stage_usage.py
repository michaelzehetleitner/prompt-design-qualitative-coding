"""Count model inputs at their actual unit of consumption, a rendered request."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from study_common.coder_stage_io import records, write_record, artifact
from .conditions import shared_opening


def usage(prompts: Path, output: Path):
    by_condition = defaultdict(Counter)
    by_role = defaultdict(Counter)
    role_targets = defaultdict(set)
    opening = shared_opening()
    for req in records(prompts):
        # The system message differs between requests; its opening section is the same in all of them.
        system = req["messages"][0]["content"]
        if system != opening and not system.startswith(opening + "\n\n"):
            raise ValueError("All requests must open with the same system instruction")
        role = req.get("speaker_role", "all")
        if not isinstance(role, str) or not role.strip():
            raise ValueError("A named speaker role must be a nonempty string")
        payload = {"messages": req["messages"], "response_schema": req["schema"]}
        wire_size = len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        count = {"requests": 1, "judgments": len(req["question_ids"]), "input_bytes": wire_size}
        by_condition[req["condition_id"]].update(count)
        by_role[role].update(count)
        role_targets[role].add(req["target_id"])
    roles = {role: {**by_role[role], "targets": len(role_targets[role])} for role in sorted(by_role)}
    with artifact(output) as stream:
        write_record(stream, {"system_instruction": opening, "by_condition": by_condition, "by_role": roles,
                              "total": {k: sum(c[k] for c in by_condition.values())
                                        for k in ("requests", "judgments", "input_bytes")}})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("prompts", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    usage(args.prompts, args.output)

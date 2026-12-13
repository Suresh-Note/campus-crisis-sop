"""Command-line entry point for generating a full manual or running a demo."""

import argparse
import json
import sys
from pathlib import Path

from .college_manual import audit_manual, build_college_manual
from .checks import preflight
from .checkpoint import Checkpoint
from .export import export, verify_reports
from .providers.groq import GroqProvider
from .providers.mock import MockProvider
from .workflow import DEMO_CASES, ROOT, read, run, run_manual


def run_and_export(provider_name, output, *, case=None, chapter_id=None, checkpoint=None, college_manual=False, publish=False, training_policy=False, generate_only=False):
    if provider_name == "groq":
        local_env = Path.cwd() / ".env"
        provider = GroqProvider(local_env if local_env.exists() else ROOT / ".env")
    elif provider_name == "mock":
        provider = MockProvider(read("demo/mock_responses.json"))
    else:
        raise ValueError(f"Unknown provider: {provider_name!r}")

    if college_manual:
        result = build_college_manual(provider, checkpoint=checkpoint, training_policy=training_policy,
                                      generate_only=generate_only)
        result["publication_requested"] = publish
    elif case is None:
        result = run_manual(provider, checkpoint=checkpoint)
    else:
        result = run(provider, case, chapter_id, checkpoint=checkpoint)
    result.update(provider=provider_name, model=getattr(provider, "model", None))
    directory = checkpoint.finish(result, output) if checkpoint else export(result, output)
    return result, directory


def continue_job(argv):
    command = argv[0]
    parser = argparse.ArgumentParser(prog=f"sop-pipeline {command}")
    parser.add_argument("directory", type=Path)
    if command == "repair":
        parser.add_argument("--section", required=True, help="Chapter ID/section title")
    args = parser.parse_args(argv[1:])
    try:
        with Checkpoint.open(args.directory, repair=getattr(args, "section", None)) as job:
            request = job.state["request"]
            output = Path(request["output"])
            if "college_scenario" in request:
                from demo.college_crisis.main import CollegeScenario, review_scenario
                scenario = CollegeScenario.model_validate(request["college_scenario"])
                directory = review_scenario(scenario, output, request["provider"], checkpoint=job)
            else:
                result, directory = run_and_export(request["provider"], output, case=request["case"],
                                              chapter_id=request["chapter"], checkpoint=job,
                                              college_manual=request.get("college_manual", False),
                                              publish=request.get("publish", False), training_policy=request.get("training_policy", False),
                                              generate_only=request.get("generate_only", False))
                if request.get("publish") and result["audit"]["publication"] == "blocked":
                    parser.exit(2, f"Publication blocked. Draft saved in {directory}\n")
            print(f"Reviewed {len(job.reviewed)} sections; reused {len(job.reused)}. {directory}")
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        parser.exit(1, f"{command} failed: {error}\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Draft and review an SOP for synthetic care handoffs.")
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] in (["resume"], ["repair"]):
        return continue_job(argv)
    if argv[:1] in (["preflight"], ["verify"], ["audit"]):
        command = argv[0]
        check_parser = argparse.ArgumentParser(prog=f"sop-pipeline {command}")
        if command in {"verify", "audit"}:
            check_parser.add_argument("directory", type=Path)
        options = check_parser.parse_args(argv[1:])
        try:
            if command == "preflight":
                print(f"Preflight passed for {preflight()} offline cases.")
            else:
                verify_reports(options.directory)
                if command == "audit":
                    result = json.loads((options.directory / "review_summary.json").read_bytes())
                    if result["case"] != "college-manual":
                        raise ValueError("Choose a five-chapter college manual")
                    audit = audit_manual(result["chapters"], training_policy=result.get("training_policy", False))
                    print(json.dumps(audit, indent=2))
                    if audit["publication"] == "blocked":
                        check_parser.exit(2)
                else:
                    print("All three report checksums match the review summary.")
        except (ValueError, OSError, KeyError, TypeError, IndexError) as error:
            check_parser.exit(1, f"{command} failed: {error}\n")
        return
    parser.epilog = (
        "Maintenance commands: preflight, verify RUN_DIRECTORY, audit RUN_DIRECTORY, resume CHECKPOINT_DIRECTORY, "
        "repair CHECKPOINT_DIRECTORY --section CHAPTER/SECTION."
    )
    parser.add_argument("--provider", choices=["mock", "groq"], default="mock")
    parser.add_argument(
        "--chapter", help="Chapter must match the selected demo"
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--case", choices=DEMO_CASES, help="Run one demonstration case")
    scope.add_argument("--handoff-manual", action="store_true", help="Run the original healthcare handoff demonstration")
    parser.add_argument("--training-policy", action="store_true", help="Use fictional college policy DEC-DRILL-1 for a synthetic exercise")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true", help="Request local publication of an eligible college manual")
    mode.add_argument("--generate-only", action="store_true", help="Save a college draft and defer its whole-manual audit")
    scope.add_argument("--all-chapters", action="store_true", help="Assemble the full draft manual")
    parser.add_argument("--output", type=Path, default=Path.cwd() / "outputs")
    parser.add_argument("--checkpoint", type=Path, help="Start a resumable review in a new checkpoint directory")
    args = parser.parse_args(argv)
    if args.generate_only and not args.all_chapters:
        parser.error("--generate-only requires --all-chapters")

    if args.training_policy and not args.all_chapters:
        parser.error("--training-policy requires --all-chapters")
    if args.publish and not args.all_chapters:
        parser.error("--publish requires --all-chapters")
    if (args.all_chapters or args.handoff_manual) and args.chapter:
        parser.error("--chapter applies to a single demo case")
    try:
        case = None if args.all_chapters or args.handoff_manual else (args.case or "supported")
        if args.checkpoint:
            request = {"output": str(args.output.resolve()), "provider": args.provider, "case": case, "chapter": args.chapter,
                       "college_manual": args.all_chapters, "publish": args.publish, "training_policy": args.training_policy,
                       "generate_only": args.generate_only}
            with Checkpoint.open(args.checkpoint, request) as job:
                result, directory = run_and_export(args.provider, args.output, case=case, chapter_id=args.chapter, checkpoint=job,
                                                   college_manual=args.all_chapters, publish=args.publish, training_policy=args.training_policy, generate_only=args.generate_only)
        else:
            result, directory = run_and_export(args.provider, args.output, case=case, chapter_id=args.chapter,
                                               college_manual=args.all_chapters, publish=args.publish, training_policy=args.training_policy, generate_only=args.generate_only)
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, IndexError) as error:
        parser.exit(1, f"Run failed: {error}\n")
    print(result["status"], directory)
    if "audit" in result:
        audit = result["audit"]
        print(f"Audit {audit['score']}/100. Publication {audit['publication']}.")
        if args.publish and audit["publication"] == "blocked":
            parser.exit(2, "Publication blocked. Draft and audit preserved.\n")

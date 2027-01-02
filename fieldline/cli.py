import argparse
import json
import shutil
import sys
from pathlib import Path

import httpx

from fieldline import dataset, extract, ingest
from fieldline.export import check_site, export_site, write_space


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fieldline")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="validate a folder of site files")
    check.add_argument("folder", type=Path)
    fetch = commands.add_parser("ingest", help="download and clean FDA reports")
    fetch.add_argument("--out", type=Path, default=Path("data"))
    build = commands.add_parser("dataset", help="group copies and split the clean reports")
    build.add_argument("--out", type=Path, default=Path("data"))
    pack = commands.add_parser("kaggle-pack", help="write the folder to upload to Kaggle")
    pack.add_argument("--data", type=Path, default=Path("data"))
    pack.add_argument("--out", type=Path, default=Path("build/kaggle"))
    teacher = commands.add_parser("teacher-pack", help="write the training reports for the big model to answer")
    teacher.add_argument("--data", type=Path, default=Path("data"))
    teacher.add_argument("--out", type=Path, default=Path("build/teacher"))
    train = commands.add_parser("train-pack", help="clean the big model's answers into training files")
    train.add_argument("--data", type=Path, default=Path("data"))
    train.add_argument("--out", type=Path, default=Path("build/train"))
    label = commands.add_parser("label", help="open the page for labelling reports by hand")
    label.add_argument("--data", type=Path, default=Path("data"))
    label.add_argument("--labels", type=Path, default=Path("golden/labels.jsonl"))
    label.add_argument("--port", type=int, default=8000)
    score = commands.add_parser("evaluate", help="score every system against the test labels")
    score.add_argument("--ai-labels", action="store_true", help="use AI drafts for reports no person has checked")
    score.add_argument("--practice", action="store_true", help="score the practice reports and save nothing")
    score.add_argument("--search", action="store_true", help="score the search instead, and save it")
    find = commands.add_parser("index", help="build the search index")
    find.add_argument("--data", type=Path, default=Path("data"))
    commands.add_parser("board", help="judge whether our model has earned each task, and save it")
    commands.add_parser("drill", help="simulate bad answers and show which safety check catches them")
    promote = commands.add_parser("promote", help="approve our model for a task; refused unless every check passes")
    promote.add_argument("task", choices=("problem_codes", "component", "outcome", "cause"))
    promote.add_argument("--by", required=True, help="your name, shown publicly on the board")
    site = commands.add_parser("export", help="write the website files from scored results")
    site.add_argument("--out", type=Path, default=Path("site/data"))
    site.add_argument("--live-url", help="address of the Hugging Face Space for live extraction")
    space = commands.add_parser("space-pack", help="write the folder to upload as the live Hugging Face Space")
    space.add_argument("--out", type=Path, default=Path("build/space"))
    serve = commands.add_parser("serve", help="open the analyst screen on this computer")
    serve.add_argument("--site", type=Path, help="site files to show (default: site/data, or the sample)")
    serve.add_argument("--ui", type=Path, default=Path("ui/dist"))
    serve.add_argument("--corrections", type=Path, default=Path("data/corrections.jsonl"))
    serve.add_argument("--host", default="127.0.0.1", help="only a container needs to change this")
    serve.add_argument("--port", type=int, default=8080)
    args = parser.parse_args(argv)
    try:
        if args.command == "ingest":
            with httpx.Client(timeout=60) as client:
                stats = ingest.fetch_sample(args.out, client)
            summary = ingest.clean_all(args.out)
            print(f"Downloaded {stats.rows} rows in {stats.requests} requests")
            print(f"Kept {summary.kept}, rejected {dict(summary.rejected)}")
            return 0
        if args.command == "dataset":
            print(f"Built {dict(dataset.run(args.out))}")
            return 0
        if args.command == "kaggle-pack":
            rows = [dataset.DatasetRow.model_validate_json(x) for x in (args.data / "dataset.jsonl").open()]
            count = extract.write_pack(rows, args.out)
            print(f"Packed {count} reports in {shutil.make_archive(str(args.out), 'zip', args.out)}")
            return 0
        if args.command == "teacher-pack":
            from fieldline.distill import write_teacher_pack

            rows = [dataset.DatasetRow.model_validate_json(x) for x in (args.data / "dataset.jsonl").open()]
            count = write_teacher_pack(rows, args.out)
            print(f"Packed {count} reports in {shutil.make_archive(str(args.out), 'zip', args.out)}")
            return 0
        if args.command == "train-pack":
            from fieldline.distill import write_train_pack

            rows = [dataset.DatasetRow.model_validate_json(x) for x in (args.data / "dataset.jsonl").open()]
            files = [args.data / "runs" / f"teacher-{n}.jsonl" for n in (1, 2)]
            result = write_train_pack(rows, files, args.out)
            shutil.make_archive(str(args.out), "zip", args.out)
            print(f"{len(result.train)} to train on, {len(result.held_out)} held out, in {args.out}.zip")
            for title, counts in (("Answers", result.reasons), ("Problem codes kept", result.codes)):
                print(f"{title}:", *(f"  {n} {name}" for name, n in counts.most_common()), sep="\n")
            return 0
        if args.command == "export":
            from fieldline.evaluate import Paths

            print(f"Wrote {export_site(Paths(), args.out, live_url=args.live_url)} reports to {args.out}")
            return 0
        if args.command == "drill":
            from fieldline import drill
            from fieldline.evaluate import Paths

            result = drill.build(Paths())
            Paths().drill.write_text(json.dumps(result.model_dump(), indent=2) + "\n")
            print(drill.as_text(result))
            return 0
        if args.command in ("board", "promote"):
            from fieldline import promotion
            from fieldline.evaluate import Paths

            paths = Paths()
            if args.command == "promote":
                promotion.promote(paths, args.task, args.by)
            board = promotion.build(paths)
            paths.board.write_text(json.dumps(board.model_dump(by_alias=True), indent=2) + "\n")
            print(promotion.as_text(board))
            return 0
        if args.command == "space-pack":
            write_space(args.out)
            print(f"Wrote the live service to {args.out}")
            return 0
        if args.command == "serve":
            import uvicorn

            from fieldline.api import create_site_app

            folder = args.site or (Path("site/data") if Path("site/data").exists() else Path("sample-data"))
            if not args.ui.exists():
                raise FileNotFoundError(f"{args.ui} is missing. Build the screen first: cd ui && npm ci && npm run build")
            app = create_site_app(folder, args.corrections, args.ui)
            print(f"Open http://127.0.0.1:{args.port}  (showing {folder}, Control+C stops it)", flush=True)
            uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
            return 0
        if args.command == "label":
            import uvicorn

            from fieldline.api import create_app

            app = create_app(args.data, args.labels, args.labels.with_name("drafts.jsonl"))
            print(f"Open http://127.0.0.1:{args.port}/label  (Control+C stops it)", flush=True)
            uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
            return 0
        if args.command == "index" or (args.command == "evaluate" and args.search):
            from fieldline import search

            folder = args.data if args.command == "index" else Path("data")
            rows = [dataset.DatasetRow.model_validate_json(x) for x in (folder / "dataset.jsonl").open()]
            rows = [r for r in rows if r.split in ("demo", "spare")]  # never the reports used for scoring
            if args.command == "index":
                search.build_index(rows, folder / "search.db")
                print(f"Indexed {len(rows)} reports")
                return 0
            result = search.evaluate_search(search.Index(folder / "search.db"), rows, search.load_queries())
            Path("results").mkdir(exist_ok=True)
            Path("results/search.json").write_text(json.dumps(result, indent=2) + "\n")
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "evaluate":
            from fieldline import evaluate

            metrics = evaluate.evaluate(evaluate.Paths(), "tune" if args.practice else "golden", args.ai_labels)
            print(f"{metrics.golden_count} reports" + (", practice only, not saved" if args.practice else ""))
            print(evaluate.as_table(metrics))
            print(f"Labels: {metrics.labels.model_dump()}")
            return 0
        print(f"OK: {check_site(args.folder)} reports")
    except (OSError, ValueError, httpx.HTTPError) as error:
        print(f"Failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

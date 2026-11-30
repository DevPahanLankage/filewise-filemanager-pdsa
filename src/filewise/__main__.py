from __future__ import annotations

import argparse
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="FileWise desktop file discovery")
    parser.add_argument("folders", nargs="*", type=Path, help="Folders to preselect")
    parser.add_argument("--demo", action="store_true", help="Create and scan six example files")
    parser.add_argument("--avl-demo", action="store_true", help="Print the AVL operation demo")
    parser.add_argument("--analysis-demo", action="store_true", help="Run the Phase 2 backend demo")
    parser.add_argument(
        "--self-check", action="store_true", help="Check startup with disposable samples"
    )
    parser.add_argument("--self-check-recycle", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_check or args.self_check_recycle:
        from filewise.selfcheck import run_self_check

        return run_self_check(recycle_fixture=args.self_check_recycle)
    if args.analysis_demo:
        from filewise.demo import run_analysis_demo

        return run_analysis_demo()
    if args.avl_demo:
        from filewise.core.indexing.demo import operation_demo

        print(operation_demo())
        return 0
    from filewise.ui.window import run_app

    return run_app(args.demo, tuple(args.folders))


if __name__ == "__main__":
    raise SystemExit(main())

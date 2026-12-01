from filewise.__main__ import main

if __name__ == "__main__":
    import sys

    try:
        raise SystemExit(main())
    except Exception:
        if "--self-check" not in sys.argv and "--self-check-recycle" not in sys.argv:
            raise
        import tempfile
        import traceback

        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", delete=False, prefix="filewise-self-check-", suffix=".log"
        ) as report:
            traceback.print_exc(file=report)
        raise SystemExit(1) from None

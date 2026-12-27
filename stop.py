"""Stop only this project's run.py, including Windows venv launcher children."""
from pathlib import Path
import psutil
import sys


def is_our_service(info, root, workbench=False):
    args = info.get("cmdline") or []
    cwd = info.get("cwd")
    if len(args) < 2 or not cwd:
        return False
    interpreter = Path(args[0])
    script_args=args[1:]
    if script_args[:1]==["-B"]:
        script_args=script_args[1:]
    if not script_args or ("--workbench" in script_args[1:]) != workbench:
        return False
    script = Path(script_args[0])
    if not interpreter.is_absolute():
        interpreter = Path(cwd) / interpreter
    if not script.is_absolute():
        script = Path(cwd) / script
    return (interpreter.resolve() == (root / ".venv/Scripts/python.exe").resolve()
            and script.resolve() == (root / "run.py").resolve())


def main():
    root = Path(__file__).resolve().parent
    targets = [p for p in psutil.process_iter(["cmdline", "cwd"]) if is_our_service(p.info, root, workbench="--workbench" in sys.argv[1:])]
    stopped = 0
    for process in reversed(targets):
        try:
            process.terminate()
            stopped += 1
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied:
            print(f"Cannot stop process {process.pid}: access denied. Use Ctrl+C in its startup window.")
            return 1
    print(f"Stopped {stopped} TenderReader process(es). Saved data is preserved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

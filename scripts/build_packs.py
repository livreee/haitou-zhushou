"""Build each local package separately. Never replace an existing package."""

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from packages import attachments, check_pack, documents, folder_for, load_config


def build(cfg, job):
    target = folder_for(cfg, job)
    files = attachments(cfg, job)
    texts = documents(cfg, job)
    if target.exists():
        check_pack(cfg, job)
        return "UNCHANGED"

    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp) / "pack"
        stage.mkdir()
        for name, src in files.items():
            shutil.copyfile(src, stage / name)
        for name, text in texts.items():
            (stage / name).write_text(text, encoding="utf-8")
        stage.rename(target)
    return "BUILT"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    try:
        cfg = load_config(args.config)
        jobs = cfg["jobs"]
    except (KeyError, OSError, ValueError) as exc:
        print("CONFIG_ERROR", str(exc))
        return 2

    made = []
    failed = 0
    skipped = [item.get("label", "?") for item in cfg.get("no_email_jobs", [])]
    for job in jobs:
        label = job.get("label", job.get("folder", "?"))
        if not job.get("to"):
            skipped.append(label)
            continue
        try:
            print(build(cfg, job), label)
            made.append(job["folder"])
        except (OSError, TypeError, ValueError, KeyError) as exc:
            failed += 1
            print("SKIP", label, str(exc))
    print("NO_EMAIL_JOBS:", len(skipped), skipped)
    print("PACKS_DONE:", len(made), made, "FAILED:", failed)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())

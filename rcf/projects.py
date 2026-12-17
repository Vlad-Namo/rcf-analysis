import shutil
from pathlib import Path

from . import formats, manifest

PROJECTS_DIR = "Projects"
DIGEST_FILE = "input.digest"
CONFIG_STUB = "# Project overrides, layered over the repo's config.toml and the defaults.\n" \
              "# See config.example.toml for every key.\n"


def root(repo, name):
    return Path(repo) / PROJECTS_DIR / name


def names(repo):
    directory = Path(repo) / PROJECTS_DIR
    return sorted(p.name for p in directory.iterdir() if p.is_dir()) if directory.is_dir() else []


def create(repo, name):
    path = root(repo, name)
    if path.exists():
        raise FileExistsError(f"project {name!r} already exists")
    (path / "Input").mkdir(parents=True)
    (path / "config.toml").write_text(CONFIG_STUB)
    return path


def delete(repo, name):
    shutil.rmtree(root(repo, name))


def clean(project):
    """Remove everything the pipeline generated, leaving Input/ and config.toml."""
    for sub in ("Internal", "Output"):
        shutil.rmtree(Path(project) / sub, ignore_errors=True)


def check_input(cfg, entries, reset=False):
    """Refuse to run against intermediates built from a different Input/.

    The manifest digest is stamped into Internal/ on first run. If Input/ has
    changed since, stop — unless `reset`, which clears Internal/ and Output/
    and stamps afresh.
    """
    stamp = cfg.internal_dir / DIGEST_FILE
    current = manifest.digest(entries)

    if reset:
        clean(cfg.root)
    elif stamp.exists() and stamp.read_text().strip() != current:
        raise SystemExit(
            "Input/ has changed since Internal/ was built — "
            "run with --reset to clear Internal/ and Output/ and start over"
        )

    formats.stamp(stamp, current)

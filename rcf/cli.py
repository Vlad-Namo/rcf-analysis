import argparse
import sys
from pathlib import Path

from . import config, manifest, projects
from .stages import REQUIRES, STAGES, Context


def resolve(names, modes):
    """Expand mode names into stage names, leaving stage names untouched."""
    out = []
    for name in names:
        out.extend(modes[name] if name in modes else [name])
    return out


def check_order(names):
    for index, name in enumerate(names):
        for needed in REQUIRES.get(name, ()):
            if needed in names and names.index(needed) > index:
                raise SystemExit(f"{name!r} must run after {needed!r}")


def confirm(args, question):
    return args.yes or input(f"{question} [y/N] ").strip().lower() == "y"


def project_root(args):
    root = projects.root(args.root, args.project)
    if root.is_dir():
        return root
    available = projects.names(args.root)
    hint = f"available: {', '.join(available)}" if available else "create one with: rcf new <name>"
    raise SystemExit(f"no project {args.project!r} in {args.root} — {hint}")


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

def cmd_projects(args, rest):
    names = projects.names(args.root)
    print("\n".join(names) if names else "no projects — create one with: rcf new <name>")


def cmd_new(args, rest):
    if not rest:
        raise SystemExit("usage: rcf new <name>")
    print(f"created {projects.create(args.root, rest[0])}")


def cmd_delete(args, rest):
    if not rest:
        raise SystemExit("usage: rcf delete <name>")
    name = rest[0]
    if not projects.root(args.root, name).is_dir():
        raise SystemExit(f"no project {name!r}")
    if confirm(args, f"delete project {name!r} and everything in it?"):
        projects.delete(args.root, name)
        print("deleted")


def cmd_clean(args, rest):
    root = project_root(args)
    if confirm(args, f"clear Internal/ and Output/ of {args.project!r}?"):
        projects.clean(root)
        print("cleaned")


def cmd_ui(args, rest):
    from .ui.server import serve
    serve(args.root, port=args.port, open_browser=not args.no_browser)


COMMANDS = {
    "projects": cmd_projects,
    "new": cmd_new,
    "delete": cmd_delete,
    "clean": cmd_clean,
    "ui": cmd_ui,
}


# --------------------------------------------------------------------------
# stages
# --------------------------------------------------------------------------

def run_stages(args, words):
    cfg = config.load(project_root(args), args.root, args.config)

    modes = cfg.section("modes")
    clashes = set(modes) & set(STAGES)
    if clashes:
        raise SystemExit(f"mode name(s) clash with stage names: {', '.join(sorted(clashes))}")

    names = resolve(words, modes)
    unknown = [name for name in names if name not in STAGES]
    if unknown:
        raise SystemExit(f"unknown stage(s): {', '.join(unknown)}")
    check_order(names)

    spec = cfg.section("selections").get(args.selection)
    if spec is None:
        raise SystemExit(f"unknown selection: {args.selection}")

    entries = manifest.scan(cfg.input_dir, cfg.section("colour_space")["mode"])
    if any(name != "check" for name in names):
        projects.check_input(cfg, entries, args.reset)

    ctx = Context(
        config=cfg,
        all_entries=entries,
        entries=manifest.select(entries, spec),
        selection=args.selection,
        show=args.show,
        force=args.force,
    )
    for name in names:
        STAGES[name](ctx)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="rcf", description="RCF analysis pipeline",
        epilog="commands: projects | new NAME | delete NAME | clean | ui. "
               "Projects live in ./Projects/ of the directory you run from.",
    )
    parser.add_argument("words", nargs="*",
                        help="a command, or stage/mode names (default: the 'default' mode)")
    parser.add_argument("--project", "-p", default="default", help="project under Projects/")
    parser.add_argument("--config", help="extra config file layered over the project's")
    parser.add_argument("--selection", "-s", default="all")
    parser.add_argument("--show", action="store_true", help="also open figures in a browser")
    parser.add_argument("--force", action="store_true", help="recompute even if artifacts are current")
    parser.add_argument("--reset", action="store_true",
                        help="clear Internal/ and Output/ before running")
    parser.add_argument("--yes", "-y", action="store_true", help="skip confirmations")
    parser.add_argument("--port", type=int, default=8765, help="port for the ui command")
    parser.add_argument("--no-browser", action="store_true", help="ui: don't open a browser")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    args.root = Path.cwd()
    words = args.words or ["default"]
    if words[0] in COMMANDS:
        COMMANDS[words[0]](args, words[1:])
    else:
        run_stages(args, words)


def ui():
    """Entry point for `rcf-ui`, equivalent to `rcf ui`."""
    main(["ui", *sys.argv[1:]])

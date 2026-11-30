#!/usr/bin/env python3
"""Link this reviewed checkout as a Codex or Claude Code skill."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", choices=("codex", "claude-code"), required=True)
    parser.add_argument("--project", type=Path, help="install under the given existing project")
    parser.add_argument("--remove", action="store_true", help="remove this checkout's link")
    args = parser.parse_args()
    parent = args.project.resolve() if args.project else Path.home()
    if not parent.is_dir():
        parser.error("install root must be an existing directory")
    agent_dir = ".agents" if args.agent == "codex" else ".claude"
    link = parent / agent_dir / "skills" / "frugal"
    try:
        installed = link.is_symlink() and link.resolve() == ROOT
        if args.remove:
            if not installed:
                parser.error("the destination is not a link to this checkout")
            link.unlink()
            print(f"Removed {link}")
        elif installed:
            print(f"Already installed at {link}")
        else:
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(ROOT, target_is_directory=True)
            print(f"Installed at {link}")
    except FileExistsError:
        print("frugal: another entry already uses this skill name", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

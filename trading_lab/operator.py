"""Interactive, host-only release tool. No command line auto-approval option."""
import argparse
from pathlib import Path

from .registry import authorize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", help="full validated trial ID")
    parser.add_argument("--root", type=Path, default=Path("runs/desk"))
    parser.add_argument("--controls", type=Path, default=Path("controls"))
    args = parser.parse_args()
    confirmation = input(f"Type APPROVE {args.trial} to release this paper version: ")
    print(authorize(args.root, args.controls, args.trial, confirmation))


if __name__ == "__main__":
    main()

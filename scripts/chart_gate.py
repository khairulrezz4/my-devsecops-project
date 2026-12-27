"""Gate a Helm chart and its rendered manifests before deployment.

Usage: python scripts/chart_gate.py <chart-dir> <manifests> --image <ref>

Every image must be the built image <ref> or pinned by digest. Prints image
names only, never manifest content.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

# The deployed chart could render differently from the checked one.
FORBIDDEN = re.compile(rb"\b(lookup|Capabilities|IsInstall|IsUpgrade|Revision)\b")
DIGEST = re.compile(r"[^\s@]+@sha256:[0-9a-f]{64}")
CONTAINER_KEYS = ("containers", "initContainers", "ephemeralContainers")


class StrictLoader(yaml.SafeLoader):
    """SafeLoader that rejects YAML a Go parser could read differently from PyYAML."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        """Reject a duplicate, merge ('<<'), or non-string key."""
        keys: set[str] = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode) or key.tag != "tag:yaml.org,2002:str" or key.value in keys:
                raise yaml.constructor.ConstructorError(problem="key is not allowed", problem_mark=key.start_mark)
            keys.add(key.value)
        return super().construct_mapping(node, deep)

    def construct_scalar(self, node: yaml.Node) -> str:
        """Reject a scalar tag on a mapping, which would hide its content."""
        if not isinstance(node, yaml.ScalarNode):
            raise yaml.constructor.ConstructorError(problem="scalar tag on a collection", problem_mark=node.start_mark)
        return super().construct_scalar(node)


# These build sets and tuples, which hide mappings from the check.
for tag in ("set", "omap", "pairs"):
    StrictLoader.add_constructor(f"tag:yaml.org,2002:{tag}", yaml.SafeLoader.construct_undefined)


def check_chart(chart: Path) -> list[str]:
    """Return problems with the chart files."""
    if chart.is_symlink() or not chart.is_dir():
        return ["the chart is not a directory"]
    errors: list[str] = []
    for path in sorted(chart.rglob("*")):
        name = repr(path.relative_to(chart).as_posix())
        if path.is_symlink():
            errors.append(f"chart file is a symlink: {name}")
        elif path.name.endswith(".tgz"):
            errors.append(f"chart holds a packaged chart: {name}")
        elif path.is_file() and (found := FORBIDDEN.search(path.read_bytes())):
            errors.append(f"chart file uses the word {found.group().decode()}: {name}")
    return errors


def check_image(value: object, built: str) -> list[str]:
    """Return problems with one value of an 'image' key."""
    if isinstance(value, dict):
        value = value.get("reference")
    if not isinstance(value, str):
        return ["an image is not a string or an image volume with a reference"]
    if value != built and not DIGEST.fullmatch(value):
        return [f"image is not pinned by digest: {value!r}"]
    return []


def check_manifests(text: str, built: str) -> list[str]:
    """Return problems with the rendered manifests."""
    try:
        documents = list(yaml.load_all(text, Loader=StrictLoader))
    except (yaml.YAMLError, ValueError):
        return ["the rendered manifests are not valid YAML, or use a duplicate, merge, or non-string key or a disallowed tag"]
    if any(document is not None and not isinstance(document, dict) for document in documents):
        return ["a rendered document is not a mapping"]
    errors: list[str] = []
    used = False
    seen: set[int] = set()
    pending: list[object] = list(documents)
    while pending:
        node = pending.pop()
        # YAML aliases can repeat or nest a node in itself; check each one once.
        if not isinstance(node, (dict, list)) or id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, list):
            pending.extend(node)
            continue
        pending.extend(node.values())
        if "image" in node:
            errors += check_image(node["image"], built)
        for key in CONTAINER_KEYS:
            if key not in node:
                continue
            items = node[key]
            if items is None and key != "containers":
                continue
            if not isinstance(items, list) or (not items and key == "containers"):
                errors.append(f"{key} is not a {'non-empty ' if key == 'containers' else ''}list")
                continue
            for item in items:
                if not isinstance(item, dict) or not isinstance(item.get("image"), str):
                    errors.append(f"an item of {key} has no image string")
                elif item["image"] == built:
                    used = True
                    if item.get("imagePullPolicy") == "Always":
                        errors.append("the built image must not set imagePullPolicy: Always")
    if not used:
        errors.append("no container uses the built image")
    return errors


def main(argv: list[str]) -> int:
    """Print ::error:: lines and return 1 when the chart or a manifest is not allowed."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("chart", type=Path)
    parser.add_argument("manifests", type=Path)
    parser.add_argument("--image", required=True)
    args = parser.parse_args(argv)
    errors = check_chart(args.chart)
    errors += check_manifests(args.manifests.read_text(encoding="utf-8"), args.image)
    for message in errors:
        print(f"::error::{message}")
    if errors:
        return 1
    print("Chart checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

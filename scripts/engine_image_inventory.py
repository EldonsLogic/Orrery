#!/usr/bin/env python3
"""QA-043: take the three inventories scripts/check_engine_image_licences.py needs from a BUILT engine image.

Writes into --out:
  apps.txt    every folder in the bench apps/ directory, plus every name in sites/apps.txt (--apps).
  pip.json    every Python distribution in every site-packages or dist-packages folder of the image, found by
              walking its filesystem, with the same fields as `check_licence_inventory.py --collect` (--pip).
  layers.txt  the external FROM images of --dockerfile (--layers). A built image records no base image names,
              so the image's own layer list must start with the layers of at least one of them.
The image is only read: containers run with no network, and its own entrypoint is replaced.
Fail closed: any docker error, empty inventory or unproven base prints one line, exits 1 and leaves no
inventory file behind.
Not covered: apt and npm packages, files copied into the image, apps mounted at run time.
Usage: engine_image_inventory.py --image REF --dockerfile FILE --out DIR
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import check_engine_image_licences as gate  # noqa: E402

BENCH = "."  # relative: the engine image's WORKDIR is the bench; if that changes, apps/ is missing and this fails
OUTPUTS = ("apps.txt", "pip.json", "layers.txt")

# The two probes run inside the image with its own python3 (-I -S: no site packages or .pth code loaded).
APPS_PROBE = """
import os, sys
bench = sys.argv[1]
names = {e.name for e in os.scandir(bench + "/apps") if e.is_dir()}
try:
    with open(bench + "/sites/apps.txt", encoding="utf-8") as listed:
        names.update(line.strip() for line in listed if line.strip())
except FileNotFoundError:
    pass
print("\\n".join(sorted(names)))
"""

PIP_PROBE = """
import json, os, sys
root, scan = sys.argv[1], sys.argv[2]
sys.path.insert(0, scan)
import check_licence_inventory as inventory

def stop(error):
    raise error

found = []
for top, folders, _ in os.walk(root, onerror=stop):
    if top == root:
        folders[:] = [f for f in folders if f not in ("proc", "sys", "dev", os.path.basename(scan))]
    found += [os.path.join(top, f) for f in folders if f in ("site-packages", "dist-packages")]
sys.path.remove(scan)
sys.path.extend(sorted(found))
print(json.dumps(inventory.collect()))
"""


class InventoryError(Exception):
    pass


def docker(*args):
    try:
        done = subprocess.run(["docker", *args], capture_output=True, text=True)
    except OSError as err:
        raise InventoryError(f"docker cannot be run: {err}") from err
    if done.returncode != 0:
        lines = done.stderr.strip().splitlines()
        raise InventoryError(f"docker {args[0]} failed ({done.returncode}): {lines[-1] if lines else 'no error text'}")
    return done.stdout


def probe(image, code, *args):
    return docker("run", "--rm", "--network", "none", "--user", "0", "-v", f"{SCRIPTS}:/scan:ro",
                  "--entrypoint", "python3", image, "-I", "-S", "-B", "-c", code, *args)


def app_inventory(image):
    names = probe(image, APPS_PROBE, BENCH).split()
    if not names:
        raise InventoryError("no app found in the image")
    return names


def pip_inventory(image):
    try:
        items = json.loads(probe(image, PIP_PROBE, "/", "/scan"))
    except ValueError as err:
        raise InventoryError(f"pip inventory is not JSON: {err}") from err
    if not items:
        raise InventoryError("no Python package found in the image")
    unique = {(i["name"], i["version"], i["licence"]): i for i in items}
    return list(unique.values())


def rootfs(ref):
    layers = json.loads(docker("image", "inspect", "--format", "{{json .RootFS.Layers}}", ref))
    if not layers:
        raise InventoryError(f"image {ref} reports no filesystem layers")
    return layers


def layer_inventory(image, dockerfile):
    try:
        text = gate.read_dockerfile(dockerfile)
    except (OSError, UnicodeDecodeError) as err:
        raise InventoryError(f"{dockerfile}: unreadable ({err.__class__.__name__})") from err
    images, _, bad = gate.dockerfile_items(text, Path(dockerfile).parent / gate.ENGINE_PINS.name)
    refs = list(dict.fromkeys(ref for _, ref in images))
    if bad or not refs or any("$" in ref for ref in refs):
        raise InventoryError(f"{dockerfile}: no FROM image, or one that cannot be read literally")
    built, proven = rootfs(image), False
    for ref in refs:
        try:
            base = rootfs(ref)
        except InventoryError:  # BuildKit does not always keep the base in the local image store
            docker("pull", "--quiet", ref)
            base = rootfs(ref)
        proven = proven or built[:len(base)] == base
    if not proven:
        raise InventoryError(f"image {image} is not built on any FROM image of {dockerfile}")
    return refs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--dockerfile", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in OUTPUTS:
        (out / name).unlink(missing_ok=True)
    try:
        apps = app_inventory(args.image)
        packages = pip_inventory(args.image)
        layers = layer_inventory(args.image, args.dockerfile)
    except InventoryError as err:
        print(f"engine image inventory failed, fail closed (ADR-0074 rule 7): {err}")
        return 1
    (out / "apps.txt").write_text("\n".join(apps) + "\n", encoding="utf-8")
    (out / "pip.json").write_text(json.dumps(packages, indent=1) + "\n", encoding="utf-8")
    (out / "layers.txt").write_text("\n".join(layers) + "\n", encoding="utf-8")
    print(f"inventory of {args.image}: {len(apps)} apps, {len(packages)} Python packages, {len(layers)} base images")
    return 0


if __name__ == "__main__":
    sys.exit(main())

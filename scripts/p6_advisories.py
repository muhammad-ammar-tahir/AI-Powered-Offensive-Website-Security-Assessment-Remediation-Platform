"""Offline lock review. Read approved OSV ZIPs without extracting files or using a network."""

import argparse
import hashlib
import json
import subprocess
import tomllib
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from l7_manifest import ROOT, digest, locked_inventory
from packaging.utils import canonicalize_name
from packaging.version import Version


def targets():
    result = defaultdict(set)
    for project in ("backend", "cli"):
        for p in tomllib.loads((ROOT / project / "uv.lock").read_text())["package"]:
            if "registry" in p["source"]:
                result["PyPI", canonicalize_name(p["name"])].add(p["version"])
    npm = json.loads((ROOT / "frontend/package-lock.json").read_text())
    for path, p in npm["packages"].items():
        if path:
            result["npm", p.get("name", path.split("node_modules/")[-1])].add(
                p["version"]
            )
    return result


def collect(path, ecosystem, locked):
    stats = Counter()
    rows = []
    with zipfile.ZipFile(path) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > 4 * 1024**3:
            raise ValueError("Oversized advisory archive")
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            if entry.file_size > 32 * 1024 * 1024:
                raise ValueError("Oversized advisory")
            doc = json.loads(archive.read(entry))
            stats["documents"] += 1
            if doc.get("withdrawn"):
                stats["withdrawn"] += 1
                continue
            meta = doc.get("database_specific", {})
            if meta.get("github_reviewed"):
                stats["github_reviewed"] += 1
            for affected in doc.get("affected", []):
                package = affected.get("package", {})
                if package.get("ecosystem") != ecosystem:
                    continue
                name = package["name"]
                if ecosystem == "PyPI":
                    name = canonicalize_name(name)
                versions = locked.get((ecosystem, name))
                if not versions:
                    continue
                ranges = [(r["type"], r["events"]) for r in affected.get("ranges", [])]
                listed = set(affected.get("versions", []))
                rows.append(
                    {
                        "ecosystem": ecosystem,
                        "package": name,
                        "id": doc["id"],
                        "aliases": sorted(doc.get("aliases", [])),
                        "modified": doc["modified"],
                        "github_reviewed": bool(meta.get("github_reviewed")),
                        "severity": meta.get("severity"),
                        "ranges": ranges,
                        "listed_count": len(listed),
                        "explicit": sorted(listed & versions),
                        "locked": sorted(versions),
                    }
                )
    if not rows:
        raise ValueError("No relevant advisory records")
    stats["package_records"] = len(rows)
    return rows, stats


def ranks(rows):
    # Use the repository's installed locked node-semver for npm, PEP 440 for PyPI.
    values = set()
    for row in rows:
        values.update(row["locked"])
        for kind, events in row["ranges"]:
            if kind in ("SEMVER", "ECOSYSTEM"):
                values.update(v for event in events for v in event.values() if v != "0")
    if rows[0]["ecosystem"] == "PyPI":
        parsed = {}
        for value in values:
            try:
                parsed[value] = Version(value)
            except ValueError:
                continue
        return parsed
    program = """
    const semver = require('semver')
    const versions = JSON.parse(require('fs').readFileSync(0, 'utf8'))
    const sorted = versions.filter(x => semver.valid(x)).sort(semver.compare)
    let rank = 0
    console.log(JSON.stringify(sorted.map((x,i) => {
      if (i && semver.compare(sorted[i-1],x)) rank++
      return [x,rank]
    })))
    """
    result = subprocess.run(
        ["node", "-e", program],
        cwd=ROOT / "frontend",
        input=json.dumps(sorted(values)),
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    return dict(json.loads(result.stdout))


def classify(row, version, order):
    if version in row["explicit"]:
        return "affected"
    uncertain = version not in order or (not row["ranges"] and not row["listed_count"])
    for kind, events in row["ranges"]:
        if kind not in ("ECOSYSTEM", "SEMVER") or version not in order or not events:
            uncertain = True
            continue
        active = started = False
        for event in events:
            if len(event) != 1:
                uncertain = True
                break
            op, value = next(iter(event.items()))
            if (op == "introduced") == started:
                uncertain = True
                break
            started = op == "introduced"
            if op == "introduced" and value == "0":
                active = True
                continue
            if value not in order:
                uncertain = True
                break
            if op == "introduced":
                active = order[version] >= order[value]
            elif op in ("fixed", "limit", "last_affected"):
                if active and (
                    order[version] < order[value]
                    or (op == "last_affected" and order[version] == order[value])
                ):
                    return "affected"
                active = False
            else:
                uncertain = True
                break
        else:
            if active:
                return "affected"
    return "review" if uncertain else "no_match"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    locked = targets()
    _, locks, _, deps = locked_inventory()
    report = {
        "locks": locks,
        "inventory_sha256": hashlib.sha256(deps.encode()).hexdigest(),
        "sources": {},
    }
    lines = []
    for eco in ("PyPI", "npm"):
        path = args.archives / (eco + ".full.zip")
        rows, stats = collect(path, eco, locked)
        order = ranks(rows)
        for row in rows:
            row["outcomes"] = {v: classify(row, v, order) for v in row["locked"]}
            stats.update(row["outcomes"].values())
            lines.append(json.dumps(row, sort_keys=True, separators=(",", ":")))
        stats["matched_pairs"] = len(
            {
                (row["package"], version)
                for row in rows
                for version, result in row["outcomes"].items()
                if result == "affected"
            }
        )
        stats["review_pairs"] = len(
            {
                (row["package"], version)
                for row in rows
                for version, result in row["outcomes"].items()
                if result == "review"
            }
        )
        stats["locked_pairs"] = sum(len(v) for (e, _), v in locked.items() if e == eco)
        report["sources"][eco] = {"sha256": digest(path), **stats}
        print(eco, dict(stats))
    data = "\n".join(sorted(lines)) + "\n"
    report["records_sha256"] = hashlib.sha256(data.encode()).hexdigest()
    args.output.mkdir(mode=0o700)
    (args.output / "records.jsonl").write_text(data)
    (args.output / "summary.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    main()

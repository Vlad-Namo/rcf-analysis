import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

IMAGE_SUFFIXES = {".png", ".tif", ".tiff", ".jpg", ".jpeg"}
DOSE_PATTERN = re.compile(r"^(?:(\d+)x)?(\d+)$")
BACKGROUND_DIR = "background"


@dataclass(frozen=True)
class Entry:
    path: Path
    condition: str
    space: str
    dose: int
    scheme: str      # the dose directory name, e.g. '3x50' — distinguishes
    replicate: str   # exposure schemes that share a total dose

    @property
    def stem(self):
        """Identifier unique within a (condition, dose) group."""
        return f"{self.scheme}_{self.replicate}"


def parse_dose(name):
    """'150' -> 150, '3x50' -> 150 (three fractions of fifty), '0' -> 0."""
    match = DOSE_PATTERN.match(name)
    if match is None:
        raise ValueError(f"dose directory {name!r} must look like '150' or '3x50'")
    fractions, per_fraction = match.groups()
    return int(per_fraction) * (int(fractions) if fractions else 1)


def colour_space(condition, mode):
    return condition.split("_")[0] if mode == "shared" else condition


def _subdirs(path):
    return sorted(p for p in path.iterdir() if p.is_dir())


def _images(path):
    return sorted(p for p in path.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)


def scan(input_dir, mode="separate"):
    """Build the manifest from an Input/<condition>/<dose>/<replicate>.png tree."""
    if not input_dir.is_dir():
        raise FileNotFoundError(f"input directory not found: {input_dir}")

    entries = []
    for condition_dir in _subdirs(input_dir):
        for dose_dir in _subdirs(condition_dir):
            if dose_dir.name == BACKGROUND_DIR:
                continue
            dose = parse_dose(dose_dir.name)
            for image in _images(dose_dir):
                entries.append(Entry(
                    path=image,
                    condition=condition_dir.name,
                    space=colour_space(condition_dir.name, mode),
                    dose=dose,
                    scheme=dose_dir.name,
                    replicate=image.stem,
                ))
    return entries


def backgrounds(input_dir, mode="separate"):
    """Background reference images per colour space, from Input/<condition>/background/."""
    out = defaultdict(list)
    for condition_dir in _subdirs(input_dir):
        directory = condition_dir / BACKGROUND_DIR
        if directory.is_dir():
            out[colour_space(condition_dir.name, mode)].extend(_images(directory))
    return dict(out)


def _grouped(entries, key):
    out = defaultdict(list)
    for entry in entries:
        out[key(entry)].append(entry)
    return dict(out)


def by_space(entries):
    return _grouped(entries, lambda e: e.space)


def by_condition(entries):
    return _grouped(entries, lambda e: e.condition)


def by_dose(entries):
    return _grouped(entries, lambda e: (e.condition, e.dose))


def select(entries, spec):
    """Filter by condition/space/dose, then cap replicates per (condition, dose)."""
    out = entries
    for field in ("condition", "space", "dose"):
        if field in spec:
            wanted = spec[field]
            wanted = wanted if isinstance(wanted, list) else [wanted]
            out = [e for e in out if getattr(e, field) in wanted]

    limit = spec.get("limit")
    if limit:
        seen = defaultdict(int)
        capped = []
        for entry in out:
            key = (entry.condition, entry.dose)
            if seen[key] < limit:
                seen[key] += 1
                capped.append(entry)
        out = capped
    return out


def digest(entries):
    """Identity of the input set, used to detect that Input/ has changed."""
    hasher = hashlib.sha256()
    for entry in sorted(entries, key=lambda e: e.path):
        hasher.update(f"{entry.path}:{entry.path.stat().st_size}".encode())
    return hasher.hexdigest()[:12]


def summary(entries, backgrounds):
    """Structured view of the manifest, for printing or serving."""
    spaces = []
    for space, group in sorted(by_space(entries).items()):
        groups = [
            {"condition": condition, "dose": dose, "n": len(items),
             "stems": [item.stem for item in items]}
            for (condition, dose), items in sorted(by_dose(group).items())
        ]
        spaces.append({"space": space, "backgrounds": len(backgrounds.get(space, [])),
                       "groups": groups})
    return {"images": len(entries), "digest": digest(entries) if entries else None,
            "spaces": spaces}

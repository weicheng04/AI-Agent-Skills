#!/usr/bin/env python3
"""Query EasyEDA/JLCEDA schematic exports without dumping raw project data."""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable


REF_RE = re.compile(r"^[A-Za-z]{1,5}[A-Za-z0-9_-]*\d+[A-Za-z0-9_-]*$")
NUMBER_RE = re.compile(r"^-?(?:\d+(?:\.\d*)?|\.\d+)$")
POINT_RE = re.compile(r"(-?(?:\d+(?:\.\d*)?|\.\d+))\s*[ ,]\s*(-?(?:\d+(?:\.\d*)?|\.\d+))")
PATH_POINT_RE = re.compile(r"\b[ML]\s*(-?(?:\d+(?:\.\d*)?|\.\d+))\s*[ ,]\s*(-?(?:\d+(?:\.\d*)?|\.\d+))", re.I)


class InputError(RuntimeError):
    pass


class UnionFind:
    def __init__(self) -> None:
        self.parent: dict[tuple[int, int], tuple[int, int]] = {}

    def find(self, point: tuple[int, int]) -> tuple[int, int]:
        self.parent.setdefault(point, point)
        if self.parent[point] != point:
            self.parent[point] = self.find(self.parent[point])
        return self.parent[point]

    def union(self, left: tuple[int, int], right: tuple[int, int]) -> None:
        left_root, right_root = self.find(left), self.find(right)
        if left_root != right_root:
            self.parent[right_root] = left_root


def point(x: Any, y: Any) -> tuple[int, int]:
    return (round(float(x) * 1000), round(float(y) * 1000))


def point_text(value: tuple[int, int]) -> str:
    return f"{value[0] / 1000:g},{value[1] / 1000:g}"


def clean(value: Any) -> str:
    return str(value).strip().strip('"')


def nonempty_strings(values: Iterable[Any]) -> list[str]:
    return [clean(value) for value in values if clean(value)]


def is_number(value: str) -> bool:
    return bool(NUMBER_RE.match(value))


def looks_like_id(value: str) -> bool:
    return value.startswith("gge") or value.startswith("uuid") or value.startswith("id_")


def preferred_text(values: Iterable[Any], fallback: str = "") -> str:
    """Return a visible semantic string while rejecting style and UUID fields."""
    ignored = {"show", "hide", "start", "end", "center", "none", "true", "false", "0", "1"}
    candidates = []
    for raw in nonempty_strings(values):
        lowered = raw.lower()
        if is_number(raw) or lowered in ignored or raw.startswith("#") or looks_like_id(lowered):
            continue
        if " " in raw or re.match(r"^[A-Za-z_][A-Za-z0-9_./:+-]*$", raw):
            candidates.append(raw)
    return candidates[-1] if candidates else fallback


@dataclass
class Pin:
    name: str | None
    at: tuple[int, int] | None
    net: str | None = None
    label: str | None = None


@dataclass
class Component:
    ref: str
    value: str = ""
    source: str = ""
    pins: list[Pin] = field(default_factory=list)


@dataclass
class Index:
    source_files: list[str] = field(default_factory=list)
    components: dict[str, Component] = field(default_factory=dict)
    net_pins: dict[str, list[tuple[str, str | None]]] = field(default_factory=lambda: defaultdict(list))
    connectivity: str = "partial"
    warnings: list[str] = field(default_factory=list)

    def add_component(self, component: Component) -> Component:
        current = self.components.get(component.ref)
        if current is None:
            self.components[component.ref] = component
            return component
        if not current.value and component.value:
            current.value = component.value
        current.pins.extend(component.pins)
        return current

    def add_net_pin(self, net: str, ref: str, pin_name: str | None) -> None:
        entry = (ref, pin_name)
        if entry not in self.net_pins[net]:
            self.net_pins[net].append(entry)


def load_json_documents(path: Path) -> list[tuple[str, Any]]:
    """Load JSON files, or JSON members of a project ZIP, without accepting arbitrary text."""
    raw_documents: list[tuple[str, str]] = []
    if path.is_file() and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                if member.is_dir() or not member.filename.lower().endswith((".json", ".esch", ".epro", ".eprj")):
                    continue
                raw_documents.append((f"{path.name}:{member.filename}", archive.read(member).decode("utf-8-sig")))
    elif path.is_dir():
        for candidate in sorted(path.rglob("*")):
            if candidate.is_file() and candidate.suffix.lower() in {".json", ".esch", ".epro", ".eprj"}:
                raw_documents.append((str(candidate), candidate.read_text(encoding="utf-8-sig")))
    elif path.is_file():
        raw_documents.append((str(path), path.read_text(encoding="utf-8-sig")))
    else:
        raise InputError(f"Input does not exist: {path}")

    documents = []
    for name, raw in raw_documents:
        try:
            documents.append((name, json.loads(raw)))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
    if not documents:
        raise InputError("No readable JSON schematic or JSON netlist was found. Export EasyEDA Standard source JSON or a JSON netlist.")
    return documents


def document_candidates(data: Any) -> Iterable[dict[str, Any]]:
    """Yield only objects that explicitly look like a schematic or a JSON netlist."""
    if isinstance(data, dict):
        if isinstance(data.get("shape"), list) or isinstance(data.get("components"), list) or isinstance(data.get("nets"), list):
            yield data
        for key in ("schematic", "schematics", "documents", "data", "dataStr", "content"):
            child = data.get(key)
            if isinstance(child, str):
                try:
                    child = json.loads(child)
                except json.JSONDecodeError:
                    continue
            if isinstance(child, list):
                for item in child:
                    yield from document_candidates(item)
            elif isinstance(child, dict):
                yield from document_candidates(child)
    elif isinstance(data, list):
        for item in data:
            yield from document_candidates(item)


def get_value(data: dict[str, Any], *names: str) -> Any:
    lowered = {str(key).lower(): value for key, value in data.items()}
    for name in names:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def parse_explicit(document: dict[str, Any], index: Index) -> bool:
    components = get_value(document, "components", "devices")
    nets = get_value(document, "nets", "netlist")
    if not isinstance(components, list) and not isinstance(nets, list):
        return False
    found = False
    if isinstance(components, list):
        for item in components:
            if not isinstance(item, dict):
                continue
            ref = clean(get_value(item, "ref", "reference", "designator", "name") or "")
            if not ref:
                continue
            component = index.add_component(Component(ref, clean(get_value(item, "value", "comment", "partNumber") or "")))
            pins = get_value(item, "pins", "pinList")
            if isinstance(pins, list):
                for position, pin_data in enumerate(pins, start=1):
                    if isinstance(pin_data, dict):
                        pin_name = clean(get_value(pin_data, "number", "pin", "name", "pinNumber") or position)
                        net = clean(get_value(pin_data, "net", "netName") or "")
                    else:
                        pin_name, net = str(position), ""
                    component.pins.append(Pin(pin_name, None, net or None))
                    if net:
                        index.add_net_pin(net, ref, pin_name)
                        found = True
    if isinstance(nets, list):
        for item in nets:
            if not isinstance(item, dict):
                continue
            net = clean(get_value(item, "name", "net", "netName") or "")
            pins = get_value(item, "pins", "connections", "nodes")
            if not net or not isinstance(pins, list):
                continue
            for pin_data in pins:
                if not isinstance(pin_data, dict):
                    continue
                ref = clean(get_value(pin_data, "ref", "reference", "designator", "component") or "")
                pin_name = clean(get_value(pin_data, "number", "pin", "name", "pinNumber") or "") or None
                if ref:
                    component = index.components.get(ref) or index.add_component(Component(ref))
                    if not any(pin.name == pin_name and pin.net == net for pin in component.pins):
                        component.pins.append(Pin(pin_name, None, net))
                    index.add_net_pin(net, ref, pin_name)
                    found = True
    if found:
        index.connectivity = "explicit"
    return found


def record_parts(shape: Any) -> list[str]:
    if isinstance(shape, str):
        return shape.split("~")
    if isinstance(shape, dict):
        shape_type = clean(get_value(shape, "type", "shapeType", "kind") or "")
        return [shape_type, *nonempty_strings(shape.values())]
    return []


def type_of(shape: Any) -> str:
    parts = record_parts(shape)
    return parts[0].upper() if parts else ""


def coordinate_pairs(text: str) -> list[tuple[int, int]]:
    return [point(x, y) for x, y in POINT_RE.findall(text)]


def shape_point(shape: Any) -> tuple[int, int] | None:
    if isinstance(shape, dict):
        x, y = get_value(shape, "x"), get_value(shape, "y")
        if x is not None and y is not None:
            try:
                return point(x, y)
            except ValueError:
                pass
    parts = record_parts(shape)
    if len(parts) > 2 and is_number(parts[1]) and is_number(parts[2]):
        return point(parts[1], parts[2])
    matches = coordinate_pairs("~".join(parts))
    return matches[0] if matches else None


def label_name(shape: Any) -> str:
    if isinstance(shape, dict):
        return clean(get_value(shape, "name", "net", "netName", "text", "value") or "")
    parts = record_parts(shape)
    # Standard EasyEDA NETLABEL records place visible text after x, y, rotation and color.
    if len(parts) > 5 and parts[5] and not is_number(parts[5]):
        return clean(parts[5])
    return preferred_text(parts[1:])


def component_from_lib(shape: Any) -> Component | None:
    raw = shape if isinstance(shape, str) else json.dumps(shape, ensure_ascii=False)
    parts = raw.split("#@$")[0].split("~") if isinstance(shape, str) else record_parts(shape)
    if not parts:
        return None
    ref_index = next((i for i, value in enumerate(parts) if REF_RE.match(value)), None)
    if ref_index is None:
        return None
    ref = parts[ref_index]
    direct_value = clean(parts[ref_index + 1]) if len(parts) > ref_index + 1 else ""
    value = (
        direct_value
        if direct_value and not is_number(direct_value) and not direct_value.startswith("#") and not looks_like_id(direct_value.lower())
        else preferred_text(parts[ref_index + 1:], "")
    )
    component = Component(ref=ref, value=value)
    pin_records = raw.split("#@$")[1:]
    for position, pin_record in enumerate(pin_records, start=1):
        fields = pin_record.split("~")
        if not fields or fields[0].upper() not in {"P", "PIN"}:
            continue
        path_points = [point(x, y) for x, y in PATH_POINT_RE.findall(pin_record)]
        pin_at = path_points[0] if path_points else None
        pin_name = next((field for field in fields[1:] if re.fullmatch(r"[A-Za-z0-9_+\-/]+", field) and field not in {"show", "hide"}), None)
        component.pins.append(Pin(pin_name or str(position), pin_at))
    return component


def parse_geometry(document: dict[str, Any], index: Index) -> bool:
    shapes = document.get("shape")
    if not isinstance(shapes, list):
        return False
    wires: list[list[tuple[int, int]]] = []
    labels: list[tuple[str, tuple[int, int]]] = []
    pins: list[tuple[str, Pin]] = []
    for shape in shapes:
        kind = type_of(shape)
        if kind in {"LIB", "SYMBOL", "COMPONENT"}:
            component = component_from_lib(shape)
            if component:
                index.add_component(component)
                pins.extend((component.ref, pin) for pin in component.pins if pin.at is not None)
        elif kind in {"WIRE", "POLYLINE"}:
            raw = shape if isinstance(shape, str) else json.dumps(shape, ensure_ascii=False)
            pairs = coordinate_pairs(raw)
            if len(pairs) >= 2:
                wires.append(pairs)
        elif kind in {"NETLABEL", "NETFLAG", "LABEL", "GLOBAL_LABEL"}:
            name, at = label_name(shape), shape_point(shape)
            if name and at:
                labels.append((name, at))

    if not wires and not pins:
        return bool(index.components)
    graph = UnionFind()
    for wire in wires:
        for left, right in zip(wire, wire[1:]):
            graph.union(left, right)
    for _, at in labels:
        graph.find(at)
    for _, pin in pins:
        if pin.at is not None:
            graph.find(pin.at)

    roots_to_labels: dict[tuple[int, int], set[str]] = defaultdict(set)
    for name, at in labels:
        roots_to_labels[graph.find(at)].add(name)
    names_to_roots: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for root, names in roots_to_labels.items():
        for name in names:
            names_to_roots[name].append(root)
    for roots in names_to_roots.values():
        for root in roots[1:]:
            graph.union(roots[0], root)

    roots_to_labels.clear()
    for name, at in labels:
        roots_to_labels[graph.find(at)].add(name)
    connected_pins = 0
    for ref, pin in pins:
        root = graph.find(pin.at)  # type: ignore[arg-type]
        names = sorted(roots_to_labels.get(root, set()))
        net = names[0] if names else f"/unlabeled/{point_text(root)}"
        pin.net = net
        index.add_net_pin(net, ref, pin.name)
        connected_pins += 1
    if connected_pins:
        index.connectivity = "geometry"
    elif index.components:
        index.warnings.append("Components were found, but their pin coordinates could not be recovered from this export.")
    return bool(index.components or labels or wires)


def parse_protel_netlist(path: Path, index: Index) -> None:
    """Parse JLCEDA Pro's text export headed `PROTEL NETLIST 2.0`."""
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise InputError(f"Cannot read Protel netlist as UTF-8: {path}") from error
    if not raw.lstrip().startswith("PROTEL NETLIST"):
        raise InputError(f"Unsupported .net file; expected a PROTEL NETLIST export: {path}")

    for block in re.findall(r"\[\s*\n(.*?)\n\*\s*\n\]", raw, re.S):
        designator = re.search(r"(?:^|\n)DESIGNATOR\s*\n([^\n]+)", block)
        if designator is None:
            continue
        part_type = re.search(r"(?:^|\n)PARTTYPE\s*\n([^\n]*)", block)
        index.add_component(Component(designator.group(1).strip(), part_type.group(1).strip() if part_type else ""))

    net_count = 0
    for block in re.findall(r"\(\s*\n(.*?)\n\)", raw, re.S):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        net = lines[0]
        for line in lines[1:]:
            match = re.match(r"(?P<ref>\S+)-(?P<pin>[^\s-]+)\s+(?P<symbol_pin>\S+)", line)
            if match is None:
                continue
            ref, pin_name = match.group("ref"), match.group("pin")
            component = index.components.get(ref) or index.add_component(Component(ref))
            if not any(pin.name == pin_name and pin.net == net for pin in component.pins):
                component.pins.append(Pin(pin_name, None, net, match.group("symbol_pin").rsplit("-", 1)[-1]))
            index.add_net_pin(net, ref, pin_name)
            net_count += 1
    if not net_count:
        raise InputError(f"No component-pin connections were found in {path}")
    index.source_files.append(str(path))
    index.connectivity = "explicit"


def build_index(input_path: str) -> Index:
    index = Index()
    path = Path(input_path)
    if path.is_file() and path.suffix.lower() == ".net":
        parse_protel_netlist(path, index)
        return index
    for source, data in load_json_documents(path):
        for document in document_candidates(data):
            before = (len(index.components), len(index.net_pins))
            explicit = parse_explicit(document, index)
            geometry = parse_geometry(document, index) if not explicit else False
            if explicit or geometry or before != (len(index.components), len(index.net_pins)):
                index.source_files.append(source)
    if not index.source_files:
        raise InputError("No supported EasyEDA schematic document was found. Export EasyEDA Standard source JSON or a JSON netlist.")
    if index.connectivity == "partial":
        index.warnings.append("Only discovery data is available; do not use it to assert signal connectivity.")
    return index


def overview(index: Index) -> dict[str, Any]:
    return {
        "source_files": index.source_files,
        "connectivity": index.connectivity,
        "component_count": len(index.components),
        "net_count": len(index.net_pins),
        "components": [{"ref": item.ref, "value": item.value} for item in sorted(index.components.values(), key=lambda item: item.ref)],
        "warnings": index.warnings,
    }


def component_result(index: Index, component: Component) -> dict[str, Any]:
    return {
        "ref": component.ref,
        "value": component.value,
        "connectivity": index.connectivity,
        "pins": [{"name": pin.name, "label": pin.label, "net": pin.net} for pin in component.pins],
        "warnings": index.warnings,
    }


def net_result(index: Index, net: str) -> dict[str, Any]:
    return {
        "name": net,
        "connectivity": index.connectivity,
        "pins": [{"ref": ref, "pin": pin} for ref, pin in sorted(index.net_pins[net])],
        "warnings": index.warnings,
    }


def run_query(index: Index, args: argparse.Namespace) -> Any:
    if args.component is not None:
        if args.component:
            component = index.components.get(args.component)
            if component is None:
                raise InputError(f"Component not found: {args.component}")
            return component_result(index, component)
        regex = re.compile(args.match or ".", re.I)
        return [component_result(index, item) for item in sorted(index.components.values(), key=lambda item: item.ref) if regex.search(item.ref) or regex.search(item.value)]
    if args.net is not None:
        if args.net:
            if args.net not in index.net_pins:
                raise InputError(f"Net not found: {args.net}")
            return net_result(index, args.net)
        regex = re.compile(args.match or ".", re.I)
        return [net_result(index, name) for name in sorted(index.net_pins) if regex.search(name)]
    raise InputError("Choose --component or --net.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("overview", "query"):
        command = commands.add_parser(name)
        command.add_argument("input", help="EasyEDA JSON file, project directory, or ZIP archive")
        if name == "query":
            target = command.add_mutually_exclusive_group(required=True)
            target.add_argument("--component", nargs="?", const="")
            target.add_argument("--net", nargs="?", const="")
            command.add_argument("--match", help="Regular expression; use with a bare --component or --net")
    args = parser.parse_args()
    try:
        index = build_index(args.input)
        result = overview(index) if args.command == "overview" else run_query(index, args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (InputError, re.error, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

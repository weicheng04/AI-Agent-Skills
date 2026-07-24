---
name: easyeda-schematic-analyzer
description: Analyze JLCEDA / EasyEDA schematic projects and exports. Use when Codex needs to inspect a 嘉立创EDA/EasyEDA Standard JSON schematic, an extracted project directory, or a project archive; list components and nets; trace USB, I2C, SPI, UART, power, or GPIO connectivity; or review a schematic's structure. Do not use for PCB-only files or when a KiCad/Cadence project is already available to schematic-analyzer.
---

# 嘉立创 EDA 原理图分析

Use `scripts/easyeda_schematic.py` to build a structural index. Do not read or paste an entire project JSON into the conversation.

## Supported inputs

- EasyEDA Standard schematic JSON containing a `shape` list.
- Extracted project directories and ZIP archives that contain such JSON files.
- JSON exports with explicit component-to-net connectivity.
- JLCEDA Pro's `PROTEL NETLIST 2.0` `.net` export.

Run `overview` first for an architecture or review question. For a named part or net, query it directly.

```bash
python3 scripts/easyeda_schematic.py overview <project-or-export>
python3 scripts/easyeda_schematic.py query <project-or-export> --component U1
python3 scripts/easyeda_schematic.py query <project-or-export> --net GND
python3 scripts/easyeda_schematic.py query <project-or-export> --net --match 'SDA|SCL|I2C'
```

`query` emits JSON. Use a precise query and summarize only the relevant fields.

## Evidence rules

- Treat a net as confirmed only when the result says `connectivity: "explicit"` or `"geometry"`.
- For `geometry`, a pin without a displayed pin number is still connected, but report it as an unnamed pin; do not invent a pin number or function.
- If the command reports `connectivity: "partial"`, state the limitation and ask for an EasyEDA Standard JSON export or a netlist export before drawing conclusions about a bus or power path.
- Confirm every signal in an interface before asserting that an interface mode is enabled. Include unconnected pins where the query reports them.
- Escalate part identity or electrical-spec questions to a part database or the part datasheet; connectivity alone does not establish electrical behaviour.

## Unsupported or ambiguous projects

Some JLCEDA Pro `.epro` files are project manifests or use a private binary/container format. The script searches the extracted project for supported schematic JSON. If none is found, stop and request one of:

1. an **EasyEDA Standard source JSON** export; or
2. a **netlist export** that contains each component pin and net name.

Do not infer connectivity from a PDF, screenshot, BOM, PCB file, component placement, or connector names.

See [references/format-support.md](references/format-support.md) for the supported-data model and limitations.

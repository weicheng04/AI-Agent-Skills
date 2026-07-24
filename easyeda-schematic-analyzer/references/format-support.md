# Input and confidence model

The parser handles two evidence levels.

| Evidence | Source | Meaning |
|---|---|---|
| `explicit` | A JSON netlist where components/pins refer to a net by name | Exact pin-to-net mapping from the export |
| `geometry` | EasyEDA Standard `shape` records with wires, net labels, and pin coordinates | Connections reconstructed from exact drawing coordinates |
| `partial` | Components or labels are found but pin geometry cannot be recovered | Discovery only; do not make connection claims |

JLCEDA Pro's `PROTEL NETLIST 2.0` `.net` export is parsed as `explicit` connectivity. It supplies the component reference, pin number, net name, and symbol pin name for each net entry, so use it as the authority for connection tracing.

For `geometry`, wire crossings are not joined unless they share an endpoint or an explicit junction coordinate. Net labels join their coordinate to other occurrences of the same name. This deliberately avoids treating unrelated crossing wires as connected.

The parser accepts common aliases in explicit JSON (`components`, `devices`, `nets`, `pins`, `ref`, `reference`, `designator`, `number`, `pin`, `net`, `netName`). It also accepts an EasyEDA Standard document with `head` and `shape` fields.

JLCEDA Pro project containers differ by editor version. An extracted directory is supported when it contains an EasyEDA Standard-like JSON schematic or an explicit JSON netlist. A manifest-only or binary-only project is not structurally analyzable by this skill; export source JSON or a netlist first.

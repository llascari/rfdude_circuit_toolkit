# Sonnet EM v19 / .SONX Format Notes

*Session notes — 2026-10-07 (AI assist)*

> **Note of 2027-01-02: an old record, kept as it was.** Since then:
>
> - `rfsolve` reads and writes `.sonx` directly: [from Sonnet](../../rfsolve/README.md#start-from-a-sonnet-project), [to Sonnet](../../rfsolve/README.md#to-sonnet). The "possible architecture" below is a plan from before that.
> - The older `.son` is plain text, not binary ([glossary](../../GLOSSARY.md#file-formats)).
> - `linebox.sonx` and `stub2_dxf_20260314a`, which the notes describe, are not in this repository.

## Sonnet in one paragraph

Sonnet Suites is a 3D *planar* EM solver based on the shielded Method of Moments
(closed metal box, "shielded domain MoM"), aimed at RFIC/MMIC/passives/packaging,
kHz–THz. Long-standing workflow: draw in Project Editor, or **import DXF/GDSII/Gerber**
via translators, define the technology stackup (optionally via a **Sonnet Technology
File, .STF**), then analyze (ABS adaptive band sweep etc.).

## Version 19 — "the new file format" release

Latest as of Oct 2026: **v19.54 (June 2026)**. Key v19 items (introduced ~19.52.2025, June 2025):

- **.SONX XML project format** — replaces binary/legacy `.son`. XML schema at
  `https://www.sonnetsoftware.com/schema/project/sonnet_project_file-1.0.xsd`.
  Designed for scripting/extensibility; legacy `.son` files are auto-imported.
- **New macro language** — a text command file (`.smc`) executed by `runmacro`
  (in Sonnet's `bin/`). Generate `.smc` from *any* language (Python, MATLAB, Julia…).
  Operations: open/save project, add circuit elements, change variable values, etc.
  - `runmacro -idgen dstub.sonx dstub_w_macroids.sonx` → injects **Macro IDs** into
    the XML so scripts can address specific elements.
  - **Macro commands only work on .sonx (v19+) — not legacy .son.**
- **Beowulf** — full-precision speed-enhanced MoM direct solver (beta in 19.52, free for
  on-maintenance HPS users; full release in a later 19.x point release).
- **XML material library** (user-extensible), **Reprise License Manager** (v18/v19
  licenses differ), migration assistant, causal dispersion (Djordjevic–Sarkar) with
  IEEE370 causality metric, AVX512/threading improvements.
- 19.52 also added: **command-line GDSII/DXF export** (tracking #14142).

## Our local linebox.sonx — anatomy

`py/dxf_output/linebox.sonx` was created by **dxfgeo (DXF import translator),
v19.52.2025, 03/13/2026** from `linebox.dxf`. Structure:

```xml
<SonnetProject Version="20" Type="GEO" xmlns=".../schema/project">
  <Header/>          created-by dxfgeo, license identifier (left out here)
  <Units/>           IN, GHZ, etc.
  <Control/>         VARSWP, DeEmbed=TRUE, DOUBLE precision, ABS Target 300
  <Geometry YDirection="Negative">
     <Dielectric .../>   Air (macro dielectricA), unnamed dielectricB
     <Conductor .../>    "Perfect Conductor", "Unknown_metal"
     <Box>               12.16 × 6.08 in, 256×256 cells, local origin (0, 6.08)
        <Level 0>  PlanarTechLayer name "0"  → ImportExportMapping DXFName="0"
                   THIN_METAL, rectangular meshing, contains the polygon
                   (1,5.58)(1,0.58)(11,0.58)(11,5.58)   ← our 10×5 line box
        <Level 1>  empty
     </Box>
  </Geometry>
  <Sweeps SweepVariables="FALSE"/>
  <Translator><DXFIMPORT ... LayerMapFile="linebox.lyr" ImportUnits="inches"
     Box 12.16×6.08, cell 0.38×0.19 ... /></Translator>
</SonnetProject>
```

Observations:

- **MacroID attributes everywhere** (`dielectricA`, `polygonA`, …) — these are exactly
  the hooks the macro language addresses; presumably `-idgen` enriches/renumbers them.
- The `<Translator><DXFIMPORT>` block **records the import recipe inside the project**
  (layer map `linebox.lyr`, units, box/cell calc) — a re-importable record of provenance.
- DXF layer "0" mapped to Sonnet metal "Unknown_metal" via the classic `.lyr` layer map.
- `Sweeps SweepVariables="FALSE"` — no dimension parameters defined yet; this is where
  parameterized sweeps would live.

## Why this matters for rfdude_circuit_toolkit

The new format + macro language is a *much* cleaner path than DXF round-tripping:

1. **Read/write `.sonx` directly** (it's plain XML with a public schema) — could
   synthesize geometry straight into Sonnet projects from Python (ezdxf geometry →
   `<PlanarPolygon>` elements), bypassing the DXF intermediate entirely.
2. **Or generate `.smc` macro files** from Python to parametrically modify existing
   projects (change variables, add polygons, set sweeps) and run via `runmacro`.
3. The existing pipeline still works: ezdxf writes DXF → dxfgeo imports → .sonx.
   The `.lyr` layer map is the contract between DXF layer names (e.g. "TOP METAL")
   and Sonnet metals — matches the "TOP METAL" layer seen in `stub2_dxf_20260314a`.

### Possible architecture sketch
```
parametric spec (Python)
   ├─→ ezdxf geometry  → .dxf  → dxfgeo + .lyr map → .sonx   (current path)
   ├─→ .sonx XML writer (direct synthesis)                   (new-format path)
   └─→ .smc macro gen → runmacro → modify/run .sonx          (parameter sweep path)
```

## Sources
- https://www.sonnetsoftware.com/products/sonnet-suites/new-features.html (v19 features)
- https://www.sonnetsoftware.com/support/sonnet-suites/release-notes-1952.html
- https://www.sonnetsoftware.com/support/sonnet-suites/versions.html (19.54, June 2026)
- https://www.sonnetsoftware.com/support/doc_19.52/Topics/Appendix/Macros/Using_Macro.htm

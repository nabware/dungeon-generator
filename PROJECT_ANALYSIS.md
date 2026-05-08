# Project Analysis

## Folder 1: `CCUP`

- Purpose: level-pack distribution folder containing set metadata, launcher assets, and set descriptors.
- Important files discovered:
  - `CCUP/level_data_mapping.json`: lookup table from `<set_id>:<level_number>` to `{dat_path, level_index}`.
  - `CCUP/Level Sets/.../*.dac`: set descriptor files that reference `.dat` file names.
  - `CCUP/Level Sets/.../*.ccx`: XML narrative/content files.
- Current data availability note:
  - In this checkout, mapped `.dat` files are not present, while `.dac` and `.ccx` files are present.
  - Rendering/parsing can run immediately when `.dat` binaries are available at the mapped path.

## Folder 2: `chips_challenge_docs`

- Purpose: documentation and extracted asset references for DAT tile IDs.
- Important files discovered:
  - `chips_challenge_docs/dat_tile_image_mapping.json`: mapping from DAT tile hex code to tile name and image file/path.
  - Static HTML/wiki exports and support files.
- Current data availability note:
  - Mapping includes absolute paths from a different local root; renderer now falls back to local sprite-root + `image_file`.

## Implemented Pipeline

The repository now contains a parser + graph + renderer pipeline:

- `level_toolkit/mappings.py`
  - Loads level lookup (`level_data_mapping.json`).
  - Resolves mapped `.dat` paths with `.dac/.ccx` fallback detection.
  - Loads tile-image mapping and resolves image assets.
- `level_toolkit/dat_parser.py`
  - Parses classic DAT binary levels into a structured `ParsedLevel`.
  - Decodes RLE tile layers into 32x32 tile arrays.
  - Extracts common optional fields (title/password/hint).
- `level_toolkit/graph_builder.py`
  - Builds tile graph (node per tile, cardinal adjacency).
  - Builds room graph (connected components over walkable tiles).
- `level_toolkit/level_renderer.py`
  - Renders parsed levels to PNG using tile images where available.
  - Uses deterministic color fallback when tile art is missing.
- `render_level.py`
  - CLI orchestration from set+level lookup to graph JSON + PNG output.

## Usage

Install Pillow:

```bash
python -m pip install pillow
```

Run render pipeline:

```bash
python render_level.py --set-id CCLP1 --level-number 1
```

Outputs:

- `outputs/<SET>_<LEVEL>/graph.json`
- `outputs/<SET>_<LEVEL>/render.png`

If DAT binary data is still missing, the command reports the exact missing path so you can drop in the needed file.

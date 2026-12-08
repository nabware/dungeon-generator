"""Build a paste-ready DAT chapter using the SFSU thesis template styles."""
from __future__ import annotations

import shutil
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont

TEMPLATE = Path(r"C:\Users\nabee\Downloads\Masters-Thesis-and-Creative-Work-Template.docx")
OUT_DIR = Path(__file__).resolve().parent
CHAPTER_DOCX = OUT_DIR / "DAT_Implementation_Chapter.docx"
FIGURE_PNG = OUT_DIR / "figure_dat_pipeline.png"
DOWNLOADS_COPY = Path(r"C:\Users\nabee\Downloads\DAT_Implementation_Chapter.docx")


def _font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    for name in (
        "C:/Windows/Fonts/timesbd.ttf" if bold else "C:/Windows/Fonts/times.ttf",
        "C:/Windows/Fonts/times.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _center_text(draw: ImageDraw.ImageDraw, xy, lines, font, fill="#111111") -> None:
    x0, y0, x1, y1 = xy
    heights = []
    widths = []
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        widths.append(bbox[2] - bbox[0])
        heights.append(bbox[3] - bbox[1])
    total_h = sum(heights) + 6 * (len(lines) - 1)
    cy = y0 + (y1 - y0 - total_h) / 2
    for line, w, h in zip(lines, widths, heights):
        draw.text(((x0 + x1 - w) / 2, cy), line, fill=fill, font=font)
        cy += h + 6


def draw_pipeline_figure(path: Path) -> None:
    width, height = 1700, 920
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    title_font = _font(30, bold=True)
    box_font = _font(22, bold=True)
    small_font = _font(18)

    def box(xy, lines, fill="#F3F3F3"):
        draw.rounded_rectangle(xy, radius=14, fill=fill, outline="#222222", width=3)
        _center_text(draw, xy, lines, box_font)

    def arrow(start, end):
        draw.line([start, end], fill="#222222", width=4)
        x, y = end
        sx, sy = start
        if abs(x - sx) >= abs(y - sy):
            direction = 1 if x > sx else -1
            draw.polygon(
                [(x, y), (x - 16 * direction, y - 9), (x - 16 * direction, y + 9)],
                fill="#222222",
            )
        else:
            direction = 1 if y > sy else -1
            draw.polygon(
                [(x, y), (x - 9, y - 16 * direction), (x + 9, y - 16 * direction)],
                fill="#222222",
            )

    draw.text((70, 28), "DAT read and write paths", fill="#111111", font=title_font)

    official = (70, 130, 430, 240)
    parsed = (670, 200, 1030, 330)
    tools = (1270, 200, 1630, 330)
    generator = (70, 360, 430, 470)
    writer = (670, 520, 1030, 650)
    files = (1270, 520, 1630, 650)
    tileworld = (1270, 740, 1630, 850)

    box(official, ["Official DAT files"], "#EFEFEF")
    box(parsed, ["ParsedLevel"], "#DCE8F5")
    box(tools, ["Graphs, renderer,", "and solver"], "#EFEFEF")
    box(generator, ["Random generator"], "#EFEFEF")
    box(writer, ["DAT writer", "(semantic or file mode)"], "#F7E8D4")
    box(files, ["RANDOM.dat +", "RANDOM.dac"], "#EFEFEF")
    box(tileworld, ["Tile World", "(MS ruleset)"], "#E4F0E4")

    arrow((430, 185), (670, 245))
    draw.text((448, 148), "parse_dat_level()", fill="#333333", font=small_font)
    arrow((430, 415), (670, 290))
    draw.text((448, 430), "in-memory layout", fill="#333333", font=small_font)
    arrow((1030, 265), (1270, 265))
    arrow((850, 330), (850, 520))
    arrow((1030, 585), (1270, 585))
    draw.text((1050, 548), "write_dat_file()", fill="#333333", font=small_font)
    arrow((1450, 650), (1450, 740))
    draw.text((1470, 678), "playable set", fill="#333333", font=small_font)

    note = (
        "Official levels are decoded into ParsedLevel; generated levels are constructed as ParsedLevel and then encoded."
    )
    draw.text((70, 880), note, fill="#333333", font=small_font)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def clear_body(doc: Document) -> None:
    body = doc.element.body
    for child in list(body):
        if child.tag == qn("w:sectPr"):
            continue
        body.remove(child)


def add_runs(paragraph, parts: list[tuple[str, str]]) -> None:
    for text, kind in parts:
        run = paragraph.add_run(text)
        run.font.name = "Times New Roman"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        run.font.size = Pt(12)
        if kind == "i":
            run.italic = True
        elif kind == "b":
            run.bold = True
        elif kind == "code":
            run.font.name = "Courier New"
            run._element.rPr.rFonts.set(qn("w:eastAsia"), "Courier New")
            run.font.size = Pt(11)


def body(doc: Document, text: str | list[tuple[str, str]]) -> None:
    p = doc.add_paragraph(style="Body")
    if isinstance(text, str):
        add_runs(p, [(text, "n")])
    else:
        add_runs(p, text)


def heading(doc: Document, text: str, level_style: str) -> None:
    p = doc.add_paragraph(text, style=level_style)
    for run in p.runs:
        run.font.name = "Times New Roman"


def add_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, header in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = ""
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(header)
        run.bold = True
        run.font.name = "Times New Roman"
        run.font.size = Pt(11)
    for r_idx, row in enumerate(rows, start=1):
        for c_idx, value in enumerate(row):
            cell = table.rows[r_idx].cells[c_idx]
            cell.text = ""
            p = cell.paragraphs[0]
            run = p.add_run(value)
            run.font.name = "Times New Roman"
            run.font.size = Pt(11)
    doc.add_paragraph()


def caption(doc: Document, text: str) -> None:
    p = doc.add_paragraph(text, style="Caption")
    for run in p.runs:
        run.italic = True


def build() -> Path:
    draw_pipeline_figure(FIGURE_PNG)
    doc = Document(str(TEMPLATE))
    clear_body(doc)

    heading(doc, "Chapter 3: DAT Format Implementation", "Heading 2")

    body(
        doc,
        [
            (
                "This chapter describes how the project reads classic Chip's Challenge level files and writes generated levels back into the same format so they can be played in Tile World. The implementation targets the Microsoft Chip's Challenge (MSCC) ",
                "n",
            ),
            ("DAT", "i"),
            (
                " binary layout, the format originally used by ",
                "n",
            ),
            ("CHIPS.DAT", "code"),
            (
                ". Parsing and encoding are not a single function. They are complementary modules that share one in-memory level representation, ",
                "n",
            ),
            ("ParsedLevel", "code"),
            (
                ", and the same on-disk conventions for headers, tile layers, run-length encoding, and optional metadata (Chip's Challenge Wiki, n.d.).",
                "n",
            ),
        ],
    )
    heading(doc, "Role in the Project", "Heading 3")
    body(
        doc,
        [
            (
                "The DAT implementation sits between two worlds. On one side are published Chip's Challenge 1 level packs, stored as binary ",
                "n",
            ),
            (".dat", "code"),
            (
                " files and located through ",
                "n",
            ),
            ("CCUP/level_data_mapping.json", "code"),
            (
                ". On the other side is a procedural generator that builds 32-by-32 room layouts in memory. Both paths must produce the same kind of object: a complete level with two tile layers, a chip count, a time limit, and a title. Downstream tools then treat that object uniformly. The renderer composites tile sprites into a PNG, the graph builder constructs tile and room graphs, and the writer emits a playable set for Tile World.",
                "n",
            ),
        ],
    )
    body(
        doc,
        [
            ("Official levels enter through ", "n"),
            ("parse_dat_level()", "code"),
            (" in ", "n"),
            ("level_toolkit/dat_parser.py", "code"),
            (". Generated levels never pass through the parser. ", "n"),
            ("generate_random_level.py", "code"),
            (" constructs a ", "n"),
            ("ParsedLevel", "code"),
            (" directly and calls ", "n"),
            ("export_playable_set()", "code"),
            (" in ", "n"),
            ("level_toolkit/dat_writer.py", "code"),
            (". ", "n"),
            ("export_dat.py", "code"),
            (
                " is the bridge between those paths: it can load a generated artifact directory or re-parse an official level and write either source back to DAT using the appropriate layer-packing mode.",
                "n",
            ),
        ],
    )

    p = doc.add_paragraph("Figure 1. DAT read and write paths", style="Figure Title")
    for run in p.runs:
        run.bold = True
    pic = doc.add_paragraph()
    pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pic.add_run().add_picture(str(FIGURE_PNG), width=Inches(6.3))
    caption(
        doc,
        "Figure 1. Official DAT files are parsed into ParsedLevel objects. Generated layouts are also stored as ParsedLevel objects. The writer encodes that shared model into a DAT file and a Tile World DAC descriptor.",
    )

    heading(doc, "The MSCC DAT Format", "Heading 3")
    body(
        doc,
        [
            (
                "A DAT file is a little-endian binary container for one or more levels (Chip's Challenge Wiki, n.d.). The file begins with a four-byte magic number and a two-byte level count. This project writes the MSCC magic value ",
                "n",
            ),
            ("0x0002AAAC", "code"),
            (
                ", which Tile World interprets as the Microsoft ruleset. Levels then follow in order. Each level is prefixed by a two-byte payload length that does not include the length field itself, so a reader can skip unread levels without decoding their tile layers.",
                "n",
            ),
        ],
    )

    p = doc.add_paragraph("Table 1. DAT File Header", style="Table Title")
    for run in p.runs:
        run.bold = True
    add_table(
        doc,
        ["Offset", "Size", "Field"],
        [
            ["0x00", "4 bytes", "Magic number (0x0002AAAC for MSCC)"],
            ["0x04", "2 bytes", "Number of levels in the file"],
            ["0x06", "varies", "First level record"],
        ],
    )
    caption(
        doc,
        "Table 1. File-level header used by both the parser and the writer. All multi-byte fields are little-endian.",
    )

    body(
        doc,
        [
            (
                "Every Chip's Challenge 1 map is exactly 32 by 32 tiles, so each layer expands to 1,024 tile identifiers. The published format stores two layers in file order: the top layer first, then the bottom layer. If a cell contains only one tile, that tile belongs on the top layer and the matching bottom cell is floor (",
                "n",
            ),
            ("0x00", "code"),
            (
                "). A movable object on terrain is the other intended pairing: the object on top, the terrain underneath (Chip's Challenge Wiki, n.d.).",
                "n",
            ),
        ],
    )

    p = doc.add_paragraph("Table 2. Per-Level Record Layout", style="Table Title")
    for run in p.runs:
        run.bold = True
    add_table(
        doc,
        ["Field", "Size", "Meaning"],
        [
            ["Level size", "2 bytes", "Byte length of the remainder of this record"],
            ["Level number", "2 bytes", "One-based index written into the blob"],
            ["Time limit", "2 bytes", "Seconds; zero means untimed"],
            ["Chips required", "2 bytes", "Chips needed to open the socket"],
            ["Map detail", "2 bytes", "Always 1 in this implementation"],
            ["Top-layer size", "2 bytes", "Compressed top-layer length"],
            ["Top layer", "variable", "RLE-compressed top tiles"],
            ["Bottom-layer size", "2 bytes", "Compressed bottom-layer length"],
            ["Bottom layer", "variable", "RLE-compressed bottom tiles"],
            ["Metadata size", "2 bytes", "Total bytes of optional chunks"],
            ["Metadata", "variable", "Title, password, hint, and related fields"],
        ],
    )
    caption(
        doc,
        "Table 2. Structure of one level inside a DAT file, matching the Chip's Challenge Wiki DAT specification and the project's encoder.",
    )

    heading(doc, "In-Memory Representation", "Heading 3")
    body(
        doc,
        [
            ("Both directions of the DAT pipeline use the frozen dataclass ", "n"),
            ("ParsedLevel", "code"),
            (" defined in ", "n"),
            ("level_toolkit/models.py", "code"),
            (
                ". The grid constants are ",
                "n",
            ),
            ("GRID_SIZE = 32", "code"),
            (" and ", "n"),
            ("TILE_COUNT = 1024", "code"),
            (
                ". Each layer is a tuple of 1,024 integer tile identifiers stored in reading order, left to right and top to bottom. The object also carries set identity, the public level number, the DAT file index, title, time limit, chips required, a path string, and a metadata dictionary for optional fields such as a hint or generator seed.",
                "n",
            ),
        ],
    )
    body(
        doc,
        [
            (
                "This shared model is what makes the rest of the toolkit format-agnostic after the first conversion step. Graph construction, PNG rendering, and playable export all consume ",
                "n",
            ),
            ("ParsedLevel", "code"),
            (
                " rather than raw bytes. The important design consequence is that the Python field names ",
                "n",
            ),
            ("bottom_layer", "code"),
            (" and ", "n"),
            ("top_layer", "code"),
            (
                " are not always a literal copy of DAT file order. Parsed official levels store the first on-disk layer in ",
                "n",
            ),
            ("bottom_layer", "code"),
            (
                ". Generated levels store terrain in ",
                "n",
            ),
            ("bottom_layer", "code"),
            (" and objects in ", "n"),
            ("top_layer", "code"),
            (
                ". The writer therefore offers two packing modes, described later, so each source is written back correctly.",
                "n",
            ),
        ],
    )

    heading(doc, "Parsing Official Levels", "Heading 3")
    body(
        doc,
        [
            ("The parser is ", "n"),
            ("parse_dat_level(dat_file, level_index, set_id, level_number)", "code"),
            (
                ". It reads the entire file, checks that the file is large enough to contain a header, reads the magic number and level count, and then walks level records until it reaches the requested one-based ",
                "n",
            ),
            ("level_index", "code"),
            (
                ". Unused records are skipped using their size prefixes. The selected blob is decoded into header fields, two compressed layers, and an optional metadata region.",
                "n",
            ),
        ],
    )
    body(
        doc,
        [
            ("Layer decoding is a straightforward RLE expander. A byte other than ", "n"),
            ("0xFF", "code"),
            (
                " is a literal tile. A ",
                "n",
            ),
            ("0xFF", "code"),
            (
                " byte introduces a run: the next byte is the repeat count, and the byte after that is the tile identifier. Decoding continues until exactly 1,024 tiles have been produced. Any other length is a parse error. The published example ",
                "n",
            ),
            ("00 FF 0A 01 00", "code"),
            (
                " expands to a floor tile, ten walls, and another floor tile (Chip's Challenge Wiki, n.d.).",
                "n",
            ),
        ],
    )
    body(
        doc,
        [
            (
                "Optional metadata is a sequence of chunks. Each chunk is a type byte, a length byte, and a payload of that length. The parser currently promotes three chunk types into named strings: type 3 (title), type 6 (password bytes as Latin-1), and type 7 (hint). Other chunk types are retained as hexadecimal strings under keys such as ",
                "n",
            ),
            ("field_4", "code"),
            (
                ". The parser does not XOR-decrypt passwords; it stores the encrypted payload. That is sufficient for analysis and rendering, because gameplay passwords are supplied again when a set is exported.",
                "n",
            ),
        ],
    )
    body(
        doc,
        [
            ("Command-line access to official levels goes through ", "n"),
            ("LevelDataMapping", "code"),
            (". A lookup key of the form ", "n"),
            ("CCLP1:1", "code"),
            (" resolves to a relative DAT path and a ", "n"),
            ("level_index", "code"),
            (". ", "n"),
            ("render_level.py", "code"),
            (" and ", "n"),
            ("solve_level.py", "code"),
            (
                " use that mapping, parse the requested level, and then build graphs or a PNG. If the mapped ",
                "n",
            ),
            (".dat", "code"),
            (
                " file is missing, the mapping reports nearby ",
                "n",
            ),
            (".dac", "code"),
            (" or ", "n"),
            (".ccx", "code"),
            (
                " files when those exist, but binary parsing still requires a DAT file.",
                "n",
            ),
        ],
    )

    heading(doc, "Encoding Generated Levels", "Heading 3")
    body(
        doc,
        [
            ("The writer is the inverse of that binary layout, not a call into the parser. ", "n"),
            ("write_dat_file()", "code"),
            (" accepts one or more ", "n"),
            ("ParsedLevel", "code"),
            (
                " objects, encodes each as a length-prefixed blob, and concatenates them after the MSCC header. ",
                "n",
            ),
            ("export_playable_set()", "code"),
            (
                " adds a Tile World descriptor and optionally copies both files into ",
                "n",
            ),
            ("CCUP/Apps/TileWorld/sets", "code"),
            (". The default set name is ", "n"),
            ("RANDOM", "code"),
            (", producing ", "n"),
            ("RANDOM.dat", "code"),
            (" and ", "n"),
            ("RANDOM.dac", "code"),
            (".", "n"),
        ],
    )
    body(
        doc,
        [
            ("Layer compression uses the same ", "n"),
            ("0xFF", "code"),
            (
                " run marker. Consecutive identical tiles are counted up to 255. A run is emitted in compressed form when the tile value is ",
                "n",
            ),
            ("0xFF", "code"),
            (
                " itself, which cannot appear as a literal, or when the run length is at least four. Shorter runs of ordinary tiles are written as repeated literals. That heuristic keeps small maps compact without expanding short sequences into three-byte codes.",
                "n",
            ),
        ],
    )

    heading(doc, "Password, Title, and Other Metadata", "Heading 4")
    body(
        doc,
        [
            (
                "MSCC passwords are not stored in plain text. Each ASCII character is XOR-encrypted with ",
                "n",
            ),
            ("0x99", "code"),
            (
                " and followed by a trailing NUL (Chip's Challenge Wiki, n.d.). The writer implements this in ",
                "n",
            ),
            ("encrypt_password()", "code"),
            (". The default password is ", "n"),
            ("PASS", "code"),
            (", which is four letters plus NUL after encryption. Titles are Latin-1, truncated to 63 characters plus NUL. Generated levels may include a hint; if the ", "n"),
            ("ParsedLevel", "code"),
            (" metadata contains a ", "n"),
            ("seed", "code"),
            (" key, the default hint is that seed so a played level can be reproduced later.", "n"),
        ],
    )
    body(
        doc,
        [
            (
                "The DAT specification requires a title and a password. Under Microsoft rules, trap links, cloner links, and a monster list should also be present, or those mechanics will not run (Chip's Challenge Wiki, n.d.). The writer therefore emits empty type-4, type-5, and type-10 chunks in addition to title, password, optional hint, and an author chunk naming ",
                "n",
            ),
            ("dungeon-generator", "code"),
            (
                ". Empty linkage lists are appropriate for the current generator, which does not yet place traps, cloners, or monsters.",
                "n",
            ),
        ],
    )

    p = doc.add_paragraph("Table 3. Metadata Chunks Written by the Encoder", style="Table Title")
    for run in p.runs:
        run.bold = True
    add_table(
        doc,
        ["Type", "Name", "This project writes"],
        [
            ["3", "Title", "Level title plus NUL"],
            ["6", "Password", "XOR 0x99 encryption plus NUL"],
            ["4", "Trap linkage", "Empty payload"],
            ["5", "Cloner linkage", "Empty payload"],
            ["10", "Monster list", "Empty payload"],
            ["7", "Hint", "Optional; seed string for generated levels"],
            ["9", "Author", "dungeon-generator"],
        ],
    )
    caption(
        doc,
        "Table 3. Optional DAT chunks emitted by dat_writer.py. Each chunk is limited to 255 payload bytes.",
    )

    heading(doc, "Layer Packing Modes", "Heading 3")
    body(
        doc,
        [
            ("The function ", "n"),
            ("pack_file_layers()", "code"),
            (
                " converts the two ",
                "n",
            ),
            ("ParsedLevel", "code"),
            (
                " arrays into DAT file order before compression. It has two modes because the two producers fill those arrays differently.",
                "n",
            ),
        ],
    )
    body(
        doc,
        [
            ("Semantic mode", "b"),
            (
                " is used for generated levels. Terrain lives in ",
                "n",
            ),
            ("bottom_layer", "code"),
            (" and items or actors live in ", "n"),
            ("top_layer", "code"),
            (
                ". For each cell, if an object is present, that object becomes the on-disk top tile and the terrain becomes the on-disk bottom tile. If the object slot is floor, the terrain is lifted into the on-disk top layer and the bottom layer is floor. That is the published MSCC convention: a lone wall or chip occupies the top layer, with floor underneath.",
                "n",
            ),
        ],
    )
    body(
        doc,
        [
            ("File mode", "b"),
            (
                " is used when re-exporting a level that already came from ",
                "n",
            ),
            ("parse_dat_level()", "code"),
            (
                ". In that case the parser stored the first on-disk layer in ",
                "n",
            ),
            ("bottom_layer", "code"),
            (" and the second in ", "n"),
            ("top_layer", "code"),
            (
                ". File mode copies those arrays without swapping, so a round trip of an official level preserves layer order. ",
                "n",
            ),
            ("export_dat.py", "code"),
            (" selects ", "n"),
            ("semantic", "code"),
            (" when loading generator artifacts and ", "n"),
            ("file", "code"),
            (" when loading an official set identifier and level number.", "n"),
        ],
    )

    p = doc.add_paragraph("Table 4. Writer Layer Modes", style="Table Title")
    for run in p.runs:
        run.bold = True
    add_table(
        doc,
        ["Mode", "Source", "What is packed into DAT order"],
        [
            [
                "semantic",
                "Random generator; export_dat.py --artifacts-dir",
                "Terrain from bottom_layer, objects from top_layer",
            ],
            [
                "file",
                "Official parse; export_dat.py --set-id",
                "Arrays kept in parser/file order",
            ],
        ],
    )
    caption(
        doc,
        "Table 4. The writer is format-compatible with the parser, but generated levels require an extra packing step before RLE encoding.",
    )

    heading(doc, "Tile World Descriptor Files", "Heading 3")
    body(
        doc,
        [
            (
                "A DAT file alone is not how Tile World discovers a custom set. The writer also emits a short ",
                "n",
            ),
            (".dac", "code"),
            (" text file containing ", "n"),
            ("file=RANDOM.dat", "code"),
            (" and ", "n"),
            ("ruleset=ms", "code"),
            (".", "n"),
        ],
    )
    body(
        doc,
        [
            (
                "The descriptor names the DAT file and selects Microsoft rules, matching the magic number in the binary header. When a Tile World sets directory is provided, both files are copied there so the RANDOM set appears in the game's set list. The player then uses the DAT password, by default ",
                "n",
            ),
            ("PASS", "code"),
            (".", "n"),
        ],
    )

    heading(doc, "Software Modules", "Heading 3")
    p = doc.add_paragraph("Table 5. DAT-Related Modules", style="Table Title")
    for run in p.runs:
        run.bold = True
    add_table(
        doc,
        ["Module", "Responsibility"],
        [
            ["level_toolkit/models.py", "ParsedLevel and 32-by-32 grid constants"],
            ["level_toolkit/dat_parser.py", "Decode DAT bytes into ParsedLevel"],
            ["level_toolkit/dat_writer.py", "Encode ParsedLevel into DAT and DAC"],
            ["level_toolkit/mappings.py", "Map set id and level number to a DAT path"],
            ["render_level.py", "Parse an official level, then render and graph it"],
            ["generate_random_level.py", "Build a layout and export a playable set"],
            ["export_dat.py", "Re-export artifacts or official levels with the correct packing mode"],
        ],
    )
    caption(
        doc,
        "Table 5. Code organization for DAT input, DAT output, and the command-line tools that invoke them.",
    )

    heading(doc, "Scope and Limitations", "Heading 3")
    body(
        doc,
        "The current implementation is complete for the project's needs: read published CC1 DAT levels, hold them as ParsedLevel objects, generate new room layouts in that same model, and write MS-rules DAT files that Tile World can open. Several format features remain out of scope. Trap and cloner linkage tables are written but empty. Monster lists are empty. Chip's Challenge 2 C2M and CCX data are not parsed. The parser stores encrypted password bytes rather than recovering the original four-letter code. Layer field names in ParsedLevel reflect two historical uses of the same structure, which is why the writer must distinguish semantic packing from file-order packing.",
    )
    body(
        doc,
        "Those limits are deliberate. The generator presently places terrain, chips, keys, locks, the player, a socket, and an exit. Until it emits traps, cloners, or walking monsters, empty MS-required chunks keep the files valid without claiming mechanics the layout does not use. If later chapters add those elements, the same writer can grow by filling the existing chunk types rather than changing the file header or RLE scheme.",
    )

    heading(doc, "Summary", "Heading 3")
    body(
        doc,
        [
            (
                "DAT support in this project is a pair of inverse operations around one level object. Official packs are decoded by ",
                "n",
            ),
            ("dat_parser.py", "code"),
            (". Generated rooms are encoded by ", "n"),
            ("dat_writer.py", "code"),
            (
                ". Both use the MSCC header, two 32-by-32 layers, FF-prefixed run-length encoding, and optional metadata chunks. The extra packing step on the generate path is the main implementation detail: it translates semantic terrain-and-object layers into the on-disk top-and-bottom convention required by Chip's Challenge and Tile World.",
                "n",
            ),
        ],
    )

    heading(doc, "References Cited in This Chapter", "Heading 3")
    body(
        doc,
        [
            (
                "Chip's Challenge Wiki. (n.d.). ",
                "n",
            ),
            ("DAT", "i"),
            (". https://wiki.bitbusters.club/DAT", "n"),
        ],
    )
    body(
        doc,
        "These citations should be merged into the report's main References section and formatted to the citation style required by the CSC 895 committee. The wiki page is the specification this implementation follows for headers, layer order, RLE, password encryption, and metadata chunk types.",
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    doc.save(str(CHAPTER_DOCX))
    shutil.copy2(CHAPTER_DOCX, DOWNLOADS_COPY)
    return CHAPTER_DOCX


if __name__ == "__main__":
    path = build()
    print(path)
    print(DOWNLOADS_COPY)

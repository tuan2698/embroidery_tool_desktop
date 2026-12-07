# Synthetic codec fixtures

Both fixtures were created for this test suite from elementary geometry. No commercial or quarantined design files were used.

- `ordered_hole.svg` draws a red rectangle with an even-odd hole and then a blue circle. The coordinates and colors are specified directly in the SVG.
- `synthetic.hus` is a hand-constructed HUS reader fixture. Its two colors use native palette entries 1 and 9. The three ArchiveLib GL test streams use one degenerate Huffman block per literal and terminate with symbol 510. Absolute needle coordinates in tenths of a millimeter are (30, 10), (35, 15), and (70, -25). The two travel targets are (10, 20) and (60, -15). The container records one color transition. Format references are the [MIT pyembroidery reader](https://github.com/EmbroidePy/pyembroidery/blob/1.5.1/pyembroidery/HusReader.py) and the [MIT OxideAV GL format notes](https://github.com/OxideAV/oxideav-embroidery/blob/master/src/gl.rs).

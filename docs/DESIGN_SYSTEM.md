# Design system

- **Type**: IBM Plex Mono (open licence, bundled), 12 px default, adjustable 9 to 20 px, tabular figures.
- **Ground** `#060708`; rules `#26292b`; values `#e9e4d8`; labels sand `#d9b36c`; quiet `#8d887c`.
- **Amber** `#f0a830` marks where you are: command line, focused window, the one main action.
- **Teal** `#2ea6a0` is structure: block titles, security names, selected tabs, link group.
- **Up** `#3fbf72`, **down** `#f0625c`, always with a sign as well as colour.
- **Chart series**, in fixed order: `#c98500 #3987e5 #199e70 #d95926 #9085e9 #d55181 #8a8f2a #1899b0`. They pass the lightness, colour-blind separation and contrast checks on the ground colour. One axis per chart.
- **Status labels**: SIMULATED is a solid amber block, MODEL and USER are dashed, the rest outlined.
- Square corners, no shadows, no gradients, no animation. Splits between windows are one pixel.
- Every function owns a grid. Do not make a generic template.

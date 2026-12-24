// The artwork leaves its upper two fifths free for type.
#let cover(art, title, sub, author, store: false) = page(
  margin: 0pt, numbering: none,
  background: image(art, width: 100%, height: 100%, fit: "cover"),
)[
  #set text(hyphenate: false, fill: rgb("#102b43"), font: ("PT Sans", "Libertinus Serif"))
  #set par(justify: false, leading: .28em)
  #let headline(line, color) = context {
    let face(size) = text(font: ("DIN", "PT Sans", "Libertinus Serif"),
      size: size, weight: "bold", fill: color, upper(line))
    let w = measure(width: 1000pt, face(40pt)).width
    let width = if store { 306pt } else { 355pt }
    face(40pt * (width / w))
  }
  #let parts = title.split(" ")
  #let byline = text(size: 14.5pt, weight: "bold", tracking: 2.3pt, upper(author))
  #place(top + center, dy: if store { 56pt } else { 23pt }, byline)
  #place(top + center, dy: if store { 83pt } else { 52pt }, headline(parts.first(), rgb("#102b43")))
  #place(top + center, dy: if store { 134pt } else { 111pt }, headline(parts.slice(1).join(" "), rgb("#cd3613")))
  #place(top + center, dy: if store { 193pt } else { 181pt }, block(width: 290pt)[
    #align(center, text(15pt, sub))
  ])
  // Match the angle of the Esc legend in escape.png.
  #let channel = link("https://t.me/devopsbrain",
    text(font: ("PT Mono", "Menlo", "DejaVu Sans Mono"), size: 9.2pt,
      weight: "bold", tracking: .025pt, fill: rgb("#102b43"), "@devopsbrain"))
  #if not store {
    place(center + horizon, dx: 125.5pt, dy: 77.3pt, rotate(-19.5deg, channel))
  }
]

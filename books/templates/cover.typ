// A typographic cover works without a background image. The store edition
// keeps its text inside the central 1828 × 2838 px at 2400 × 3405 px.
#let cover(art, title, sub, author, store: false) = page(
  margin: 0pt, numbering: none, fill: rgb("#f8f2e7"),
  background: if art != none { image(art, width: 100%, height: 100%, fit: "cover") },
)[
  #set text(hyphenate: false, fill: rgb("#172c40"))
  #set par(justify: false, leading: .37em)
  #let rust = rgb("#a04016")
  #let sans = ("PT Sans", "Arial", "Libertinus Serif")
  #if art == none {
    place(bottom + left, rect(width: 100%, height: 21%, fill: rgb("#172c40")))
    place(bottom + right, dx: -60pt, rect(width: 26pt, height: 26%, fill: rust))
  }
  #pad(x: 65pt, top: 83pt)[
    #if author != "" { text(font: sans, size: 15pt, weight: "bold", author) }
    #v(40pt)
    #line(length: 44pt, stroke: 3pt + rust)
    #v(9pt)
    #text(size: if title.len() > 42 { 26pt } else { 34pt }, weight: "bold", title)
    #if sub != "" {
      v(13pt)
      text(font: sans, size: 15pt, fill: rust, sub)
    }
  ]
]

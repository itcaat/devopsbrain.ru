#let ink = rgb("#172c40")
#let accent = rgb("#a04016")
#let paper = rgb("#fdf4e6")
#let sans = ("PT Sans", "Arial", "Libertinus Serif")
#let sides = if sys.inputs.at("binding", default: "screen") == "print" {
  (inside: 20mm, outside: 15mm)
} else {
  (x: 17.5mm)
}
#set page(paper: "a5", margin: (..sides, top: 17mm, bottom: 19mm),
  numbering: "1", number-align: center + bottom)
#let justified = sys.inputs.at("alignment", default: "justify") == "justify"
#set text(font: ("Libertinus Serif", "PT Serif"), size: 11.5pt, fill: ink, hyphenate: justified)
#set par(justify: justified, leading: .65em, spacing: if justified { .74em } else { 1.10em })
// Keep existing hyphenated words intact even when automatic hyphenation is off.
#show regex("[А-Яа-яЁёA-Za-z]+(-[А-Яа-яЁёA-Za-z]+)+"): word => if justified { word } else { box(word) }
#set heading(numbering: none)
#show heading: set text(hyphenate: false)
#show heading: set par(justify: false, leading: .38em)
#show heading.where(level: 1): set text(size: 20pt)
#show heading.where(level: 2): set text(size: 14pt, fill: accent)
#show heading.where(level: 3): set text(size: 12pt, fill: accent)
#show link: set text(fill: accent)
#show figure: set block(breakable: false, above: 1em, below: 1em)
#show figure.caption: set text(font: sans, size: 9.5pt, fill: rgb("#455668"))
#show figure.caption: set par(leading: .4em, justify: false)
#set figure(numbering: none)
#show table: set text(font: sans, size: 9.3pt, fill: ink)
#show table: set par(justify: false, leading: .4em)
#set table(stroke: (x: none, y: .35pt + rgb("#c2c8ce")), inset: (x: 4pt, y: 4.5pt),
  fill: (_, row) => if row == 0 { ink } else if calc.even(row) { rgb("#f2f4f6") })
#show table.cell.where(y: 0): set text(fill: white, weight: "bold")
#let rule() = line(length: 13mm, stroke: 1.6pt + accent)
#let tag(body) = text(font: sans, weight: "bold", size: 9pt, tracking: 1pt, fill: accent, upper(body))

#let cover(art, title, sub, author) = page(margin: 0mm, numbering: none, background: image(art, width: 100%, height: 100%, fit: "cover"))[
  #set text(hyphenate: false)
  #set par(justify: false, leading: .25em)
  #pad(x: 12mm, top: 10mm)[
    #if author != "" { block(below: 4mm, text(font: sans, size: 14pt, author)) }
    #text(size: 34pt, weight: "bold", title)
    #v(2mm)
    #block(width: 94%)[#text(font: sans, size: 13.5pt, sub)]
  ]
]
#let titlepage(title, sub, author) = page(numbering: none)[
  #set par(justify: false, leading: .3em)
  #set text(hyphenate: false)
  #v(18%)
  #if author != "" { block(below: 8mm, text(font: sans, size: 15pt, weight: "bold", author)) }
  #rule()
  #v(5mm)
  #text(29pt, weight: "bold", title)
  #v(6mm)
  #text(font: sans, size: 14pt, fill: accent, sub)
]
// A paper-coloured vignette. Keep the centre of the engraving at full contrast.
#let scene(path, alt: none, opener: false) = layout(size => {
  let w = size.width * (if opener { 1 } else { 0.94 })
  let art = image(path, width: w, alt: alt)
  let h = measure(art).height
  let clear = white.transparentize(100%)
  let fade(a) = gradient.linear(
    (white, 0%), (white, 4%), (white.transparentize(50%), 35%),
    (white.transparentize(94%), 76%), (clear, 100%), angle: a,
  )
  let gap = if opener { 0pt } else { 1.15em }
  align(center, block(width: w, height: h, breakable: false, above: gap, below: gap, {
    place(top + left, art)
    // Cover the last pixel even when viewers round the photo and fill differently.
    for (x, a) in ((left, 0deg), (right, 180deg)) {
      place(top + x, rect(width: w * 0.08, height: h, outset: 1pt, fill: fade(a)))
    }
    for (y, a, r) in ((top, 90deg, 0.08), (bottom, 270deg, 0.115)) {
      place(y + left, rect(width: w, height: h * r, outset: 1pt, fill: fade(a)))
    }
    for (corner, origin, r) in (
      (left + top, (0%, 0%), 0.19), (right + top, (100%, 0%), 0.15),
      (left + bottom, (0%, 100%), 0.16), (right + bottom, (100%, 100%), 0.21),
    ) {
      let wash = gradient.radial(
        (white, 0%), (white, 22%), (white.transparentize(62%), 60%),
        (clear, 100%), center: origin, radius: 100%,
      )
      place(corner, rect(width: w * r, height: h * r, fill: wash))
    }
  }))
})
#let story-figures(descriptions, body) = {
  show figure: fig => {
    if fig.body.func() == image and fig.body.source in descriptions {
      scene(fig.body.source, alt: descriptions.at(fig.body.source))
    } else { fig }
  }
  body
}
#let opener(title, art, id) = {
  pagebreak(weak: true)
  v(8%)
  let parts = title.split(". ")
  show heading.where(level: 1): it => {
    if parts.len() > 1 {
      tag("Часть " + parts.first())
      v(5pt)
    }
    text(size: 23pt, weight: "bold", if parts.len() > 1 { parts.slice(1).join(". ") } else { title })
  }
  [#heading(level: 1, title) #label(id)]
  v(10mm)
  if art != none { art }
}
#let compact(body, tight: false) = {
  set par(leading: if justified { .56em } else { .60em }, spacing: if justified { .63em } else { .98em })
  set par(leading: .55em, spacing: .90em) if tight and not justified
  body
}
#let form(body) = {
  pagebreak(weak: true)
  set text(size: 10.5pt)
  set par(leading: .57em, spacing: .64em)
  set table(stroke: .35pt + rgb("#c2c8ce"))
  body
}
#let section(title, id, n: none, appendix: false) = {
  pagebreak(weak: true)
  let prefix = if n == none { "" } else { str(n) + ". " }
  show heading.where(level: 1): it => {
    if n != none {
      tag((if appendix { "Приложение " } else { "Глава " }) + str(n))
      v(5pt)
    } else {
      rule()
      v(6pt)
    }
    text(size: 20pt, weight: "bold", title)
    v(5pt)
  }
  [#heading(level: 1, prefix + title) #label(id)]
}
#let contents() = context {
  let items = query(heading.where(level: 1))
  set text(size: 11pt, hyphenate: false)
  set par(leading: 2pt, spacing: 4pt, justify: false)
  show link: set text(fill: ink)
  block(below: 9pt, text(size: 20pt, weight: "bold", [Содержание]))
  let gap = 6pt
  for item in items {
    let name = str(item.label)
    if name == "part-4" and items.len() > 40 {
      pagebreak()
      gap = 4pt
    }
    let part = name.starts-with("part-")
    if part or name == "appendix-1" { v(7pt) }
    if name == "appendix-1" {
      block(above: 9pt, below: 9pt, tag("Приложения"))
    }
    let title = item.body.fields().at("text", default: "")
    let prefix = title.match(regex("^[0-9]+[.] "))
    let indent = if prefix == none { 0pt } else { 4mm }
    let target = item.location()
    let num = counter(page).at(target).first()
    block(width: 100%, inset: (left: indent), breakable: false,
      above: if prefix == none { 9pt } else { 3pt }, below: 3pt)[
      #link(target)[
        #set text(font: sans, size: 11.5pt, fill: accent, weight: "bold") if part
        #set par(leading: 3pt)
        #let entry(body) = [#body #box(width: 1fr, repeat(text(fill: luma(180), [. ])))]
        #if prefix == none {
          grid(columns: (1fr, 20pt), align: (left, right + bottom), gutter: 3pt,
            entry(item.body), str(num))
        } else {
          grid(columns: (auto, 1fr, 20pt), align: (left, left, right + bottom), gutter: 3pt,
            prefix.text.trim(), entry(title.slice(prefix.end)), str(num))
        }
      ]
    ]
    v(if part { 9pt } else { gap })
  }
}
#let backcover(body) = page(fill: paper, numbering: none)[
  #set par(justify: false)
  #set text(hyphenate: false, size: 14pt)
  #v(12%)
  #rule()
  #v(6mm)
  #body
]

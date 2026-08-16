"""Replace every native Word equation with dollar-delimited LaTeX text.

The script is intended for MathType-oriented handoff. It preserves the DOCX
package, paragraph positions, display grouping, and equation numbers while
changing only OMML equation payloads in ``word/document.xml``.
"""

from __future__ import annotations

import argparse
import copy
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree

from consolidate_display_equations import REPLACEMENTS
from normalize_word_equations import DISPLAY_EQUATIONS, M, NS, W, omml_from_latex


XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def visible_math(math: etree._Element) -> str:
    return "".join(math.xpath(".//m:t/text()", namespaces=NS))


def all_latex_sources() -> list[str]:
    equations = list(DISPLAY_EQUATIONS.values())
    equations.extend(
        payload
        for blocks in REPLACEMENTS.values()
        for kind, payload in blocks
        if kind == "math"
    )
    return equations


def latex_lookup(transform: etree.XSLT) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for latex in all_latex_sources():
        visible = visible_math(omml_from_latex(latex, transform))
        previous = lookup.get(visible)
        if previous is not None and previous != latex:
            raise RuntimeError(
                f"Ambiguous rendered equation {visible!r}: {previous!r} vs {latex!r}"
            )
        lookup[visible] = latex
    return lookup


def latex_run(latex: str, template_paragraph: etree._Element) -> etree._Element:
    run = etree.Element(f"{W}r")
    source_rpr = template_paragraph.find(".//w:r/w:rPr", namespaces=NS)
    if source_rpr is not None:
        run.append(copy.deepcopy(source_rpr))
    else:
        rpr = etree.SubElement(run, f"{W}rPr")
        fonts = etree.SubElement(rpr, f"{W}rFonts")
        for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
            fonts.set(f"{W}{attribute}", "Times New Roman")
        size = etree.SubElement(rpr, f"{W}sz")
        size.set(f"{W}val", "20")
        size_cs = etree.SubElement(rpr, f"{W}szCs")
        size_cs.set(f"{W}val", "20")

    text = etree.SubElement(run, f"{W}t")
    text.set(XML_SPACE, "preserve")
    text.text = f"${latex}$"
    return run


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--mml2omml",
        type=Path,
        default=Path(r"C:\Program Files\Microsoft Office\root\Office16\MML2OMML.XSL"),
    )
    args = parser.parse_args()

    transform = etree.XSLT(etree.parse(str(args.mml2omml)))
    lookup = latex_lookup(transform)

    with ZipFile(args.input, "r") as source_zip:
        members = {name: source_zip.read(name) for name in source_zip.namelist()}
    root = etree.fromstring(members["word/document.xml"])

    math_paragraphs = list(root.xpath(".//m:oMathPara", namespaces=NS))
    replaced: list[str] = []
    for math_paragraph in math_paragraphs:
        equations = math_paragraph.xpath("./m:oMath", namespaces=NS)
        if len(equations) != 1:
            raise RuntimeError(
                f"Expected one equation per display paragraph, found {len(equations)}"
            )
        visible = visible_math(equations[0])
        latex = lookup.get(visible)
        if latex is None:
            raise RuntimeError(f"No LaTeX source found for Word equation: {visible!r}")

        word_paragraph = math_paragraph.getparent()
        if word_paragraph.tag != f"{W}p":
            raise RuntimeError("Equation container is not a Word paragraph")
        word_paragraph.replace(math_paragraph, latex_run(latex, word_paragraph))
        replaced.append(latex)

    expected = all_latex_sources()
    if len(replaced) != len(expected):
        raise RuntimeError(
            f"Replaced {len(replaced)} equations; expected {len(expected)}"
        )
    remaining = root.xpath(".//m:oMath | .//m:oMathPara", namespaces=NS)
    if remaining:
        raise RuntimeError(f"Native Word equation elements remain: {len(remaining)}")

    members["word/document.xml"] = etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.output, "w", ZIP_DEFLATED) as output_zip:
        for name, payload in members.items():
            output_zip.writestr(name, payload)

    print({"output": str(args.output), "latex_equations": len(replaced)})


if __name__ == "__main__":
    main()

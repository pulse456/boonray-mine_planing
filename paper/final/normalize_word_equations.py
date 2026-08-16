"""Replace plain-text mathematics with native structured Word equations.

The script edits only ``word/document.xml`` in a copy of the manuscript. It
preserves all non-target paragraphs, tables, figures, styles, relationships,
and document metadata byte-for-byte.  Formula locations follow the repository
manuscript exactly; the mathematical payload is converted from LaTeX to MathML
and then through Microsoft's MML2OMML transform.
"""

from __future__ import annotations

import argparse
import copy
import math
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree


REPO_ROOT = Path(__file__).resolve().parents[2]
LATEX2MATHML = REPO_ROOT / "tmp/latex2mathml_pkg"
if LATEX2MATHML.is_dir():
    sys.path.insert(0, str(LATEX2MATHML))

try:
    from latex2mathml.converter import convert as latex_to_mathml
except ImportError as exc:  # pragma: no cover - explicit operator guidance
    raise RuntimeError(
        "latex2mathml is required. Install it into tmp/latex2mathml_pkg."
    ) from exc


NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
W = f"{{{NS['w']}}}"
M = f"{{{NS['m']}}}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


DISPLAY_EQUATIONS = {
    "Q(s,d,v,ℓ) = (u, τ, ΔSOC, source, evidence tier)":
        r"Q(s,d,v,\ell)=(u,\tau,\Delta\mathrm{SOC},\mathrm{source},\mathrm{evidence\ tier})",
    "SOC(i,t) − ∑ e∈P(a) ΔSOC(e) ≥ 21.581%,   ΔSOC(e)≥0":
        r"\mathrm{SOC}(i,t)-\sum_{e\in P(a)}{\Delta\mathrm{SOC}(e)}\geq 21.581\%,\quad \Delta\mathrm{SOC}(e)\geq 0",
    "C[H] = T[H] + 1.009L + 1.150D + 0.040I[L] − 0.045S − 0.038p + jκ":
        r"C[\mathrm{H}]=T[\mathrm{H}]+1.009L+1.150D+0.040I[\mathrm{L}]-0.045S-0.038p+j\kappa",
    "C[B] = T[B] + W[B] + 1.621I[B] + 4 + 9q + 461.848h":
        r"C[\mathrm{B}]=T[\mathrm{B}]+W[\mathrm{B}]+1.621I[\mathrm{B}]+4+9q+461.848h",
    "minₓ  ∑ i∈B ∑ k∈A(i)  c(i,k) x(i,k)":
        r"\min_{x}\ \sum_{i\in B}{\sum_{k\in A(i)}{c(i,k)x(i,k)}}",
    "∑ k∈A(i) x(i,k)=1 (i∈B);  ∑ i:k∈A(i) x(i,k)≤1 (k∈U∪D)":
        r"\sum_{k\in A(i)}{x(i,k)}=1\ (i\in B);\quad \sum_{i:\,k\in A(i)}{x(i,k)}\leq 1\ (k\in U\cup D)",
    "ΔH(B,j) = |B| max(0, t(j) − t(B))":
        r"\Delta H(B,j)=\lvert B\rvert\max\!\left(0,t(j)-t(B)\right)",
    "V(B,t) = θ [1 + λρ(t)] min(1, m*/|B|)":
        r"V(B,t)=\theta\left[1+\lambda\rho(t)\right]\min\!\left(1,\frac{m^{\ast}}{\lvert B\rvert}\right)",
    "W(t) = W₀ + (W₁ − W₀) min[1, (T − t)/H]":
        r"W(t)=W_{0}+\left(W_{1}-W_{0}\right)\min\!\left[1,\frac{T-t}{H}\right]",
}


INLINE_BY_PREFIX: dict[str, dict[str, str]] = {
    "Direct speed calibration has first priority.": {
        "g⁺=max(g,0)": r"g^{+}=\max(g,0)",
        "g⁻=min(g,0)": r"g^{-}=\min(g,0)",
        "C(x;l,u)=min(u,max(l,x))": r"C(x;l,u)=\min\!\left(u,\max(l,x)\right)",
        "C(31−1.15g⁺+0.55|g⁻|;10,42)": r"C\!\left(31-1.15g^{+}+0.55\lvert g^{-}\rvert;10,42\right)",
        "C(23−1.70g⁺+0.55|g⁻|;8,42)": r"C\!\left(23-1.70g^{+}+0.55\lvert g^{-}\rvert;8,42\right)",
        "max(0.18, b+a g⁺−r|g⁻|)": r"\max\!\left(0.18,b+ag^{+}-r\lvert g^{-}\rvert\right)",
        "(b,a,r)=(0.72,0.018,0.008)": r"(b,a,r)=(0.72,0.018,0.008)",
        "(3.15,0.045,0.012)": r"(3.15,0.045,0.012)",
        "5,710×2×2×2": r"5{,}710\times2\times2\times2",
    },
    "For executable completion,": {
        "aᵤ=1.2": r"a_{u}=1.2",
        "aᵣ=0.025": r"a_{r}=0.025",
        "L=8": r"L=8",
        "u=C(u₀−aᵤmax(Δg,0)+0.35max(−Δg,0);L,45)":
            r"u=C\!\left(u_{0}-a_{u}\max(\Delta g,0)+0.35\max(-\Delta g,0);L,45\right)",
        "r=max{0.15,r₀[1+aᵣmax(Δg,0)][1−min(0.006max(−Δg,0),0.12)]}":
            r"r=\max\!\left\{0.15,r_{0}\left[1+a_{r}\max(\Delta g,0)\right]\left[1-\min\!\left(0.006\max(-\Delta g,0),0.12\right)\right]\right\}",
        "Δg": r"\Delta g",
    },
    "Loaded-from-empty inference uses": {
        "u=C[u₀(0.76−min(0.012g⁺,0.16));8,45]":
            r"u=C\!\left[u_{0}\left(0.76-\min(0.012g^{+},0.16)\right);8,45\right]",
        "r=max[0.15,r₀(4+0.08g⁺)]":
            r"r=\max\!\left[0.15,r_{0}(4+0.08g^{+})\right]",
        "u=C[u₀(1.22+min(0.006|g⁻|,0.10));10,45]":
            r"u=C\!\left[u_{0}\left(1.22+\min(0.006\lvert g^{-}\rvert,0.10)\right);10,45\right]",
        "r=max(0.15,0.24r₀)": r"r=\max(0.15,0.24r_{0})",
        "(u,r)": r"(u,r)",
        "(1.03,0.92)": r"(1.03,0.92)",
        "(0.98,1.08)": r"(0.98,1.08)",
        "[8,45]": r"[8,45]",
    },
    "Here j and q are zero-based slot indices;": {
        "L=max(0, loader availability−arrival)":
            r"L=\max\!\left(0,\mathrm{loader\ availability}-\mathrm{arrival}\right)",
        "D=0": r"D=0",
        "I[L]=max(0,nℓ−mean(nℓ))":
            r"I[\mathrm{L}]=\max\!\left(0,n_{\ell}-\operatorname{mean}(n_{\ell})\right)",
        "S=min(SOCrem,50)": r"S=\min(\mathrm{SOC}_{\mathrm{rem}},50)",
        "SOCrem": r"\mathrm{SOC}_{\mathrm{rem}}",
        "W[B]=max[0,max(bay availability, earliest full-pack ready)−arrival]":
            r"W[\mathrm{B}]=\max\!\left[0,\max(\mathrm{bay\ availability},\mathrm{earliest\ full\!\mbox{-}\!pack\ ready})-\mathrm{arrival}\right]",
        "I[B]=max(0,ns−mean(ns))":
            r"I[\mathrm{B}]=\max\!\left(0,n_{s}-\operatorname{mean}(n_{s})\right)",
        "h=max(0,19−arrival SOC)":
            r"h=\max\!\left(0,19-\mathrm{arrival\ SOC}\right)",
        "κ=0": r"\kappa=0",
        "T[H]": r"T[\mathrm{H}]",
        "T[B]": r"T[\mathrm{B}]",
        "9q": r"9q",
        "κ": r"\kappa",
    },
    "For chunk B,": {
        "d=max(0,b−|U|)": r"d=\max(0,b-\lvert U\rvert)",
        "D={d1,…,dd}": r"D=\{d_{1},\ldots,d_{d}\}",
        "A(i)=Jp(i)∪D": r"A(i)=J_{p}(i)\cup D",
        "k∈A(i)": r"k\in A(i)",
        "round(1000C[H])": r"\operatorname{round}(1000C[\mathrm{H}])",
        "round(1000C[B])": r"\operatorname{round}(1000C[\mathrm{B}])",
        "round(1000Treturn)": r"\operatorname{round}(1000T_{\mathrm{return}})",
        "round(1000M)": r"\operatorname{round}(1000M)",
        "M=10⁶": r"M=10^{6}",
        "Jp(i)": r"J_{p}(i)",
        "x(i,k)": r"x(i,k)",
        "c(i,k)": r"c(i,k)",
    },
    "The collector can accumulate 100 simultaneous requests,": {
        "min(8, ceiling(b/10)+2)": r"\min\!\left(8,\lceil b/10\rceil+2\right)",
        "ceiling(b/5)+2": r"\lceil b/5\rceil+2",
        "b=20": r"b=20",
    },
    "The network has a source with supply b,": {
        "M=10⁶": r"M=10^{6}",
        "10⁹": r"10^{9}",
        "d=0": r"d=0",
    },
    "The indexed task nodes are assignment placeholders,": {
        "κ=0": r"\kappa=0",
        "9q": r"9q",
    },
    "Here θ is the base value,": {
        "max(0, available−t(B))": r"\max\!\left(0,\mathrm{available}-t(B)\right)",
        "max[0, max(bay available, earliest full-pack ready)−t(B)]":
            r"\max\!\left[0,\max(\mathrm{bay\ available},\mathrm{earliest\ full\!\mbox{-}\!pack\ ready})-t(B)\right]",
        "W₁=2.1": r"W_{1}=2.1",
        "m*=6": r"m^{\ast}=6",
        "θ=0.6": r"\theta=0.6",
        "λ=0.35": r"\lambda=0.35",
        "ρ(t)": r"\rho(t)",
        "t(B)": r"t(B)",
        "m*": r"m^{\ast}",
        "θ": r"\theta",
        "λ": r"\lambda",
    },
    "If a truck already in the batch is within": {
        "W₁=2.1": r"W_{1}=2.1",
        "W₀=0.15": r"W_{0}=0.15",
    },
    "Here W₀=0.15 min is the minimum window,": {
        "W₀=0.15": r"W_{0}=0.15",
        "W₁=2.10": r"W_{1}=2.10",
        "H=120": r"H=120",
    },
    "The collector first pops the earliest eligibility event": {
        "B∪{j}": r"B\cup\{j\}",
        "|B|": r"\lvert B\rvert",
        "ΔH≤V": r"\Delta H\leq V",
        "t(j)": r"t(j)",
    },
    "A zero-wait MCF control sets": {
        "W=0": r"W=0",
    },
    "The locked-protocol experiment completed": {
        "MCSE=212.0": r"\mathrm{MCSE}=212.0",
        "paired standardized effect=-1.10": r"\mathrm{paired\ standardized\ effect}=-1.10",
        "MCSE=191.0": r"\mathrm{MCSE}=191.0",
        "paired standardized effect=-1.18": r"\mathrm{paired\ standardized\ effect}=-1.18",
    },
    "Independent seeds 20261001–20261020 form": {
        "2×2": r"2\times2",
        "top-k=1,000": r"\mathrm{top}\!\mbox{-}\!k=1{,}000",
    },
}


def omml_from_latex(latex: str, transform: etree.XSLT) -> etree._Element:
    mathml = latex_to_mathml(latex, display="inline")
    mathml_root = etree.fromstring(mathml.encode("utf-8"))
    omml = transform(mathml_root).getroot()
    if omml.tag != f"{M}oMath":
        candidates = omml.xpath(".//m:oMath", namespaces=NS)
        if not candidates:
            raise RuntimeError(f"No oMath generated for {latex!r}")
        omml = candidates[0]
    return copy.deepcopy(omml)


def paragraph_text(paragraph: etree._Element) -> str:
    return "".join(paragraph.xpath(".//w:t/text() | .//m:t/text()", namespaces=NS))


def text_run(value: str, run_properties: etree._Element | None) -> etree._Element:
    run = etree.Element(f"{W}r")
    if run_properties is not None:
        run.append(copy.deepcopy(run_properties))
    node = etree.SubElement(run, f"{W}t")
    if value.startswith(" ") or value.endswith(" "):
        node.set(XML_SPACE, "preserve")
    node.text = value
    return run


def tokenize(text: str, replacements: dict[str, str]) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    cursor = 0
    while cursor < len(text):
        matches = [
            (text.find(source, cursor), -len(source), source, latex)
            for source, latex in replacements.items()
            if text.find(source, cursor) >= 0
        ]
        if not matches:
            result.append(("text", text[cursor:]))
            break
        index, _negative_length, source, latex = min(matches)
        if index > cursor:
            result.append(("text", text[cursor:index]))
        result.append(("math", latex))
        cursor = index + len(source)
    return result


def replace_inline_paragraph(
    paragraph: etree._Element,
    replacements: dict[str, str],
    transform: etree.XSLT,
) -> int:
    original = paragraph_text(paragraph)
    tokens = tokenize(original, replacements)
    count = sum(kind == "math" for kind, _value in tokens)
    if not count:
        return 0
    first_rpr = paragraph.find(".//w:r/w:rPr", namespaces=NS)
    for child in list(paragraph):
        if child.tag != f"{W}pPr":
            paragraph.remove(child)
    for kind, value in tokens:
        if kind == "text" and value:
            paragraph.append(text_run(value, first_rpr))
        elif kind == "math":
            paragraph.append(omml_from_latex(value, transform))
    return count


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

    with ZipFile(args.input, "r") as source_zip:
        members = {name: source_zip.read(name) for name in source_zip.namelist()}
    root = etree.fromstring(members["word/document.xml"])

    display_count = 0
    for math_node in list(root.xpath(".//m:oMath", namespaces=NS)):
        visible = "".join(math_node.xpath(".//m:t/text()", namespaces=NS))
        latex = DISPLAY_EQUATIONS.get(visible)
        if latex is None:
            continue
        math_node.getparent().replace(math_node, omml_from_latex(latex, transform))
        display_count += 1
    if display_count != len(DISPLAY_EQUATIONS):
        raise RuntimeError(
            f"Replaced {display_count} display equations; expected {len(DISPLAY_EQUATIONS)}"
        )

    inline_count = 0
    matched_prefixes: set[str] = set()
    for paragraph in root.xpath(".//w:p", namespaces=NS):
        visible = paragraph_text(paragraph)
        for prefix, replacements in INLINE_BY_PREFIX.items():
            if visible.startswith(prefix):
                inline_count += replace_inline_paragraph(paragraph, replacements, transform)
                matched_prefixes.add(prefix)
                break
    missing_prefixes = sorted(set(INLINE_BY_PREFIX) - matched_prefixes)
    if missing_prefixes:
        raise RuntimeError(f"Inline target paragraphs not found: {missing_prefixes}")
    if inline_count < 50:
        raise RuntimeError(f"Only {inline_count} inline equations were rebuilt")

    members["word/document.xml"] = etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", standalone="yes"
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.output, "w", ZIP_DEFLATED) as output_zip:
        for name, payload in members.items():
            output_zip.writestr(name, payload)
    print({"output": str(args.output), "display_equations": display_count,
           "inline_equations": inline_count})


if __name__ == "__main__":
    main()

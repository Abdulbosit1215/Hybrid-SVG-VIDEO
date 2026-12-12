"""Static composition linter for Layer 1 SVGs and Layer 2 HTML overlays."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from pydantic import BaseModel, Field

HEAVY_SVG_FILTERS = {
    "fegaussianblur",
    "feturbulence",
    "fedisplacementmap",
    "fedropshadow",
    "feconvolvematrix",
}

NON_RENDERED_CONTAINERS = {
    "defs",
    "clippath",
    "mask",
    "pattern",
    "symbol",
    "marker",
}

BANNED_JS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bDate\.now\s*\("), "Non-deterministic Date.now() is banned in Layer 2."),
    (re.compile(r"\bnew\s+Date\s*\("), "Non-deterministic new Date() is banned in Layer 2."),
    (re.compile(r"\bsetTimeout\s*\("), "Timer-based setTimeout() is banned; drive animation from __seekTo(t)."),
    (re.compile(r"\bsetInterval\s*\("), "Timer-based setInterval() is banned; drive animation from __seekTo(t)."),
    (re.compile(r"\bMath\.random\s*\("), "Unseeded Math.random() is banned in Layer 2; use deterministic math."),
]

RGBA_RE = re.compile(
    r"rgba\s*\(\s*[\d.]+\s*,\s*[\d.]+\s*,\s*[\d.]+\s*,\s*([\d.]+)\s*\)",
    re.IGNORECASE,
)
HEX8_RE = re.compile(r"^#([0-9a-f]{8})$", re.IGNORECASE)
HEX4_RE = re.compile(r"^#([0-9a-f]{4})$", re.IGNORECASE)
TRANSPARENT_BG_CSS_RE = re.compile(
    r"background(?:-color)?\s*:\s*(?:transparent|rgba\s*\([^)]*,\s*0(?:\.0+)?\s*\))",
    re.IGNORECASE,
)
SCRIPT_TAG_RE = re.compile(r"<script\b[^>]*>(.*?)</script>", re.IGNORECASE | re.DOTALL)
JS_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
JS_LINE_COMMENT_RE = re.compile(r"(^|[^\:])//[^\n]*")


class ValidationResult(BaseModel):
    ok: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    has_heavy_filters: bool = False
    element_count: int = 0


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def _is_color_opaque(color: str) -> bool:
    c = color.strip().lower()
    if not c or c in ("none", "transparent"):
        return False
    m_rgba = RGBA_RE.search(c)
    if m_rgba:
        try:
            return float(m_rgba.group(1)) >= 1.0
        except ValueError:
            return False
    m_hex8 = HEX8_RE.match(c)
    if m_hex8:
        return m_hex8.group(1)[6:8].lower() == "ff"
    m_hex4 = HEX4_RE.match(c)
    if m_hex4:
        return m_hex4.group(1)[3].lower() == "f"
    return True


def _parse_style_map(style: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in style.split(";"):
        if ":" in item:
            k, v = item.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _is_zero_coord(val: str | None) -> bool:
    if val is None or val.strip() == "":
        return True
    cleaned = val.strip().lower().removesuffix("px").removesuffix("%")
    try:
        return abs(float(cleaned)) < 1e-6
    except ValueError:
        return False


def _is_opaque_background_rect(elem: ET.Element, root_w: str | None, root_h: str | None) -> bool:
    if not (_is_zero_coord(elem.attrib.get("x")) and _is_zero_coord(elem.attrib.get("y"))):
        return False

    w = (elem.attrib.get("width") or "").strip()
    h = (elem.attrib.get("height") or "").strip()
    covers_w = w == "100%" or (root_w is not None and w == root_w)
    covers_h = h == "100%" or (root_h is not None and h == root_h)
    if not (covers_w and covers_h):
        return False

    style_map = _parse_style_map(elem.attrib.get("style") or "")
    fill = style_map.get("fill", elem.attrib.get("fill") or "#000000")
    if not _is_color_opaque(fill):
        return False

    fill_opacity = style_map.get("fill-opacity", elem.attrib.get("fill-opacity") or "1")
    opacity = style_map.get("opacity", elem.attrib.get("opacity") or "1")
    try:
        if float(fill_opacity) < 1.0 or float(opacity) < 1.0:
            return False
    except ValueError:
        return False
    return True


def validate_svg(svg_content: str) -> ValidationResult:
    """Validate a Layer 1 SVG against hybrid pipeline hard rules."""
    errors: list[str] = []
    warnings: list[str] = []

    try:
        root = ET.fromstring(svg_content)
    except ET.ParseError as exc:
        return ValidationResult(ok=False, errors=[f"Invalid SVG XML: {exc}"])

    if _local_tag(root.tag) != "svg":
        errors.append(f"Root element must be <svg>, got <{_local_tag(root.tag)}>.")

    root_w = root.attrib.get("width")
    root_h = root.attrib.get("height")
    has_bg_rect = False
    has_heavy_filters = False
    element_count = 0

    def _walk(node: ET.Element, in_non_rendered: bool) -> None:
        nonlocal has_bg_rect, has_heavy_filters, element_count
        element_count += 1
        tag = _local_tag(node.tag)
        if tag in ("text", "tspan", "textpath"):
            errors.append(
                f"Layer 1 SVG contains <{tag}>. Typography must live in Layer 2 so RIFE never smears text."
            )
        if tag in HEAVY_SVG_FILTERS:
            has_heavy_filters = True
        if not in_non_rendered and tag == "rect" and _is_opaque_background_rect(node, root_w, root_h):
            has_bg_rect = True

        child_non_rendered = in_non_rendered or (tag in NON_RENDERED_CONTAINERS)
        for child in node:
            _walk(child, child_non_rendered)

    _walk(root, False)

    if not has_bg_rect:
        errors.append(
            'Layer 1 SVG must include a rendered opaque background <rect width="100%" height="100%" fill="..."> '
            "outside <defs>/<clipPath> to prevent RIFE alpha-channel corruption."
        )

    return ValidationResult(
        ok=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        has_heavy_filters=has_heavy_filters,
        element_count=element_count,
    )


def _strip_js_comments(js_code: str) -> str:
    no_block = JS_BLOCK_COMMENT_RE.sub("", js_code)
    return JS_LINE_COMMENT_RE.sub(r"\1", no_block)


def validate_html_overlay(html_content: str) -> ValidationResult:
    """Validate a Layer 2 HTML overlay for determinism, transparency, and seek contract."""
    errors: list[str] = []
    warnings: list[str] = []

    scripts = SCRIPT_TAG_RE.findall(html_content)
    cleaned_js = "\n".join(_strip_js_comments(s) for s in scripts) if scripts else _strip_js_comments(html_content)

    if "__seekTo" not in cleaned_js:
        errors.append(
            "Layer 2 HTML must expose window.__seekTo(t) inside <script> for deterministic 60fps frame capture."
        )

    if not TRANSPARENT_BG_CSS_RE.search(html_content):
        errors.append(
            "Layer 2 HTML must explicitly set a transparent background in CSS (e.g. background: transparent)."
        )

    uses_gsap = "gsap.timeline" in cleaned_js
    if uses_gsap and not re.search(r"paused\s*:\s*true", cleaned_js):
        errors.append(
            "Layer 2 HTML uses gsap.timeline() without paused: true. Timelines must be paused and driven by __seekTo(t)."
        )

    for pattern, message in BANNED_JS_PATTERNS:
        if pattern.search(cleaned_js):
            errors.append(message)

    if "requestAnimationFrame" in cleaned_js:
        warnings.append(
            "requestAnimationFrame detected in Layer 2 HTML; ensure animation state is strictly controlled by __seekTo(t)."
        )

    return ValidationResult(
        ok=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )

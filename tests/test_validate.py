"""Tests for Layer 1 SVG and Layer 2 HTML composition linter."""

from __future__ import annotations

from hybrid_video.validate import validate_html_overlay, validate_svg


def test_valid_svg_passes_and_detects_heavy_filters() -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080">
      <defs><filter id="b"><feGaussianBlur stdDeviation="20"/></filter></defs>
      <rect width="100%" height="100%" fill="#07090f"/>
      <circle cx="500" cy="500" r="100" fill="#38bdf8" filter="url(#b)"/>
    </svg>"""
    res = validate_svg(svg)
    assert res.ok is True
    assert res.has_heavy_filters is True


def test_svg_with_text_fails() -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080">
      <rect width="100%" height="100%" fill="#000"/>
      <text x="10" y="50">Do not put text in Layer 1</text>
    </svg>"""
    res = validate_svg(svg)
    assert res.ok is False
    assert any("<text>" in e for e in res.errors)


def test_svg_without_opaque_bg_rect_fails() -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080">
      <rect width="100%" height="100%" fill="none"/>
      <circle cx="100" cy="100" r="50" fill="#fff"/>
    </svg>"""
    res = validate_svg(svg)
    assert res.ok is False
    assert any("opaque background" in e for e in res.errors)


def test_valid_html_overlay_passes() -> None:
    html = """<html><head><style>body { background: transparent; }</style></head>
    <body><script>
      const tl = gsap.timeline({ paused: true });
      window.__seekTo = (t) => tl.time(t);
    </script></body></html>"""
    res = validate_html_overlay(html)
    assert res.ok is True


def test_html_overlay_catches_nondeterminism_and_unpaused_gsap() -> None:
    html = """<html><head><style>body { background: #000; }</style></head>
    <body><script>
      const tl = gsap.timeline();
      setTimeout(() => console.log(Date.now(), Math.random()), 100);
    </script></body></html>"""
    res = validate_html_overlay(html)
    assert res.ok is False
    assert len(res.errors) >= 5


def test_svg_rejects_defs_only_rect_and_translucent_rgba() -> None:
    svg_defs = """<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080">
      <defs><clipPath id="c"><rect width="100%" height="100%" fill="#000"/></clipPath></defs>
      <circle cx="100" cy="100" r="50" fill="#fff"/>
    </svg>"""
    assert validate_svg(svg_defs).ok is False

    svg_rgba = """<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080">
      <rect width="100%" height="100%" fill="rgba(0, 0, 0, 0.5)"/>
    </svg>"""
    assert validate_svg(svg_rgba).ok is False


def test_html_overlay_ignores_js_comments_mentioning_banned_apis() -> None:
    html = """<html><head><style>html, body { background: transparent; }</style></head>
    <body><script>
      // Never use Date.now() or Math.random() here
      window.__seekTo = (t) => {};
    </script></body></html>"""
    res = validate_html_overlay(html)
    assert res.ok is True

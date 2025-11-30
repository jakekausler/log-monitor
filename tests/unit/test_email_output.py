"""Tests for email output module."""

import pytest

from log_monitor.output.email import markdown_to_html


class TestMarkdownToHtml:
    """Tests for markdown to HTML conversion."""

    def test_converts_headers(self):
        """Markdown headers become HTML headers."""
        md = "# Title\n\n## Section\n\nParagraph text."
        html = markdown_to_html(md)

        assert "<h1>Title</h1>" in html
        assert "<h2>Section</h2>" in html
        assert "<p>Paragraph text.</p>" in html

    def test_converts_lists(self):
        """Markdown lists become HTML lists."""
        md = "- Item 1\n- Item 2\n- Item 3"
        html = markdown_to_html(md)

        assert "<ul>" in html
        assert "<li>Item 1</li>" in html
        assert "<li>Item 2</li>" in html

    def test_converts_bold_and_italic(self):
        """Bold and italic formatting is preserved."""
        md = "This is **bold** and *italic* text."
        html = markdown_to_html(md)

        assert "<strong>bold</strong>" in html
        assert "<em>italic</em>" in html

    def test_preserves_emoji(self):
        """Emoji characters are preserved."""
        md = "🔴 **Critical Error**\n\n⚠️ Warning"
        html = markdown_to_html(md)

        assert "🔴" in html
        assert "⚠️" in html

    def test_wraps_in_html_template(self):
        """Output includes HTML document structure."""
        md = "# Test"
        html = markdown_to_html(md)

        assert "<!DOCTYPE html>" in html
        assert "<html" in html
        assert "</html>" in html
        assert "<body" in html

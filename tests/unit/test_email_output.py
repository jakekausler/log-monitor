"""Tests for email output module."""

from unittest.mock import MagicMock, patch

import pytest

from log_monitor.config import EmailConfig, SmtpConfig
from log_monitor.output.email import EmailSender, markdown_to_html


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


class TestEmailSender:
    """Tests for EmailSender class."""

    @pytest.fixture
    def config(self):
        """Create email config."""
        return EmailConfig(
            enabled=True,
            smtp=SmtpConfig(
                host="smtp.gmail.com",
                port=587,
                tls="starttls",
                username="sender@gmail.com",
                password="app-password",
            ),
            from_addr="homelab@example.com",
            to=["admin@example.com"],
            subject_format="Log Summary - {date}",
        )

    @pytest.fixture
    def sender(self, config):
        """Create EmailSender instance."""
        return EmailSender(config)

    def test_send_creates_multipart_message(self, sender):
        """send() creates proper email structure."""
        with patch("log_monitor.output.email.smtplib.SMTP") as mock_smtp:
            mock_server = MagicMock()
            mock_smtp.return_value.__enter__.return_value = mock_server

            sender.send(
                markdown_content="# Test Report\n\nAll good.",
                date="2025-11-30",
            )

            # Verify send was called
            mock_server.send_message.assert_called_once()
            msg = mock_server.send_message.call_args[0][0]

            assert msg["Subject"] == "Log Summary - 2025-11-30"
            assert msg["From"] == "homelab@example.com"
            assert msg["To"] == "admin@example.com"

    def test_send_includes_both_text_and_html(self, sender):
        """Email includes both plain text and HTML parts."""
        with patch("log_monitor.output.email.smtplib.SMTP") as mock_smtp:
            mock_server = MagicMock()
            mock_smtp.return_value.__enter__.return_value = mock_server

            sender.send(
                markdown_content="# Test Report",
                date="2025-11-30",
            )

            msg = mock_server.send_message.call_args[0][0]

            # Should be multipart/alternative
            assert msg.is_multipart()
            parts = list(msg.walk())
            content_types = [p.get_content_type() for p in parts]

            assert "text/plain" in content_types
            assert "text/html" in content_types

    def test_send_uses_starttls(self, sender):
        """send() uses STARTTLS when configured."""
        with patch("log_monitor.output.email.smtplib.SMTP") as mock_smtp:
            mock_server = MagicMock()
            mock_smtp.return_value.__enter__.return_value = mock_server

            sender.send(
                markdown_content="# Test",
                date="2025-11-30",
            )

            mock_server.starttls.assert_called_once()
            mock_server.login.assert_called_once_with("sender@gmail.com", "app-password")

    def test_send_to_multiple_recipients(self, config):
        """send() sends to multiple recipients."""
        config.to = ["admin@example.com", "oncall@example.com"]
        sender = EmailSender(config)

        with patch("log_monitor.output.email.smtplib.SMTP") as mock_smtp:
            mock_server = MagicMock()
            mock_smtp.return_value.__enter__.return_value = mock_server

            sender.send(
                markdown_content="# Test",
                date="2025-11-30",
            )

            msg = mock_server.send_message.call_args[0][0]
            assert "admin@example.com" in msg["To"]
            assert "oncall@example.com" in msg["To"]


class TestEmailTlsModes:
    """Tests for different TLS modes."""

    def test_ssl_mode_uses_smtp_ssl(self):
        """tls: ssl uses SMTP_SSL."""
        config = EmailConfig(
            enabled=True,
            smtp=SmtpConfig(
                host="smtp.gmail.com",
                port=465,
                tls="ssl",
                username="user",
                password="pass",
            ),
            from_addr="sender@example.com",
            to=["recipient@example.com"],
        )
        sender = EmailSender(config)

        with patch("log_monitor.output.email.smtplib.SMTP_SSL") as mock_smtp_ssl:
            mock_server = MagicMock()
            mock_smtp_ssl.return_value.__enter__.return_value = mock_server

            sender.send("# Test", "2025-11-30")

            mock_smtp_ssl.assert_called_once_with("smtp.gmail.com", 465)
            mock_server.login.assert_called_once()
            mock_server.send_message.assert_called_once()

    def test_none_tls_mode_no_starttls(self):
        """tls: none skips STARTTLS."""
        config = EmailConfig(
            enabled=True,
            smtp=SmtpConfig(
                host="localhost",
                port=25,
                tls="none",
                username="",
                password="",
            ),
            from_addr="sender@example.com",
            to=["recipient@example.com"],
        )
        sender = EmailSender(config)

        with patch("log_monitor.output.email.smtplib.SMTP") as mock_smtp:
            mock_server = MagicMock()
            mock_smtp.return_value.__enter__.return_value = mock_server

            sender.send("# Test", "2025-11-30")

            mock_server.starttls.assert_not_called()
            mock_server.login.assert_not_called()  # No credentials
            mock_server.send_message.assert_called_once()

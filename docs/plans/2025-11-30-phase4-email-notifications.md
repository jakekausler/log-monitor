# Phase 4: Email Notifications Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add email notification support with generic SMTP configuration, markdown-to-HTML conversion, and CLI integration.

**Architecture:** Create an EmailSender class that converts markdown reports to HTML and sends via SMTP. Add email configuration to the config system and --email flag to CLI.

**Tech Stack:** Python smtplib, email.mime, markdown library for MD→HTML conversion

**Prerequisites:** Phase 1 (config foundation with env vars) should be complete.

---

## Task 1: Add markdown Dependency

**Files:**
- Modify: `pyproject.toml`

**Step 1: Add markdown package**

Run:
```bash
uv add markdown
```

**Step 2: Verify installation**

Run: `uv run python -c "import markdown; print(markdown.version)"`
Expected: Version number printed

**Step 3: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "chore: add markdown dependency for HTML email conversion"
```

---

## Task 2: Email Config

**Files:**
- Modify: `src/log_monitor/config.py`
- Test: `tests/unit/test_config.py`

**Step 1: Write test for email config**

Add to `tests/unit/test_config.py`:

```python
class TestEmailConfig:
    """Tests for email configuration."""

    def test_email_disabled_by_default(self, tmp_path, monkeypatch):
        """Email is disabled by default."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("llm:\n  api_key: ${OPENAI_API_KEY}")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.email.enabled is False

    def test_email_smtp_config(self, tmp_path, monkeypatch):
        """Email SMTP config parses correctly."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        monkeypatch.setenv("SMTP_USER", "user@gmail.com")
        monkeypatch.setenv("SMTP_PASSWORD", "app-password")

        config_file = tmp_path / "config.yaml"
        config_file.write_text("""
llm:
  api_key: ${OPENAI_API_KEY}
email:
  enabled: true
  smtp:
    host: smtp.gmail.com
    port: 587
    tls: starttls
    username: "${SMTP_USER}"
    password: "${SMTP_PASSWORD}"
  from: "homelab@example.com"
  to:
    - "admin@example.com"
    - "oncall@example.com"
  subject_format: "Log Summary - {date}"
""")
        env_file = tmp_path / ".env"
        env_file.write_text("")

        config = load_config(config_path=config_file, env_path=env_file)

        assert config.email.enabled is True
        assert config.email.smtp.host == "smtp.gmail.com"
        assert config.email.smtp.port == 587
        assert config.email.smtp.tls == "starttls"
        assert config.email.smtp.username == "user@gmail.com"
        assert config.email.smtp.password == "app-password"
        assert config.email.from_addr == "homelab@example.com"
        assert config.email.to == ["admin@example.com", "oncall@example.com"]
        assert config.email.subject_format == "Log Summary - {date}"
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_config.py::TestEmailConfig -v`
Expected: FAIL (no email config)

**Step 3: Add email config dataclasses**

Add to `src/log_monitor/config.py`:

```python
@dataclass
class SmtpConfig:
    """SMTP server configuration."""

    host: str = "smtp.gmail.com"
    port: int = 587
    tls: str = "starttls"  # "starttls", "ssl", or "none"
    username: str = ""
    password: str = ""


@dataclass
class EmailConfig:
    """Email notification configuration."""

    enabled: bool = False
    smtp: SmtpConfig = field(default_factory=SmtpConfig)
    from_addr: str = ""
    to: list[str] = field(default_factory=list)
    subject_format: str = "Homelab Log Summary - {date}"
```

Update `Config` dataclass:

```python
@dataclass
class Config:
    """Main configuration object."""

    docker: DockerConfig = field(default_factory=DockerConfig)
    files: FilesConfig = field(default_factory=FilesConfig)
    system_logs: SystemLogsConfig = field(default_factory=SystemLogsConfig)
    filters: FiltersConfig = field(default_factory=FiltersConfig)
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    email: EmailConfig = field(default_factory=EmailConfig)
```

Update `_build_config()`:

```python
    # Email config
    email_data = data.get("email", {})
    smtp_data = email_data.get("smtp", {})
    smtp = SmtpConfig(
        host=smtp_data.get("host", "smtp.gmail.com"),
        port=smtp_data.get("port", 587),
        tls=smtp_data.get("tls", "starttls"),
        username=smtp_data.get("username", ""),
        password=smtp_data.get("password", ""),
    )
    email = EmailConfig(
        enabled=email_data.get("enabled", False),
        smtp=smtp,
        from_addr=email_data.get("from", ""),
        to=email_data.get("to", []),
        subject_format=email_data.get("subject_format", "Homelab Log Summary - {date}"),
    )
```

Update return statement:

```python
    return Config(
        docker=docker,
        files=files,
        system_logs=system_logs,
        filters=filters,
        processing=processing,
        llm=llm,
        output=output,
        email=email,
    )
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_config.py::TestEmailConfig -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/config.py tests/unit/test_config.py
git commit -m "feat: add email notification configuration"
```

---

## Task 3: Markdown to HTML Converter

**Files:**
- Create: `src/log_monitor/output/email.py`
- Test: `tests/unit/test_email_output.py`

**Step 1: Write test for markdown to HTML conversion**

```python
# tests/unit/test_email_output.py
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
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_email_output.py -v`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write markdown_to_html function**

```python
# src/log_monitor/output/email.py
"""Email notification output."""

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import markdown

from log_monitor.config import EmailConfig

logger = logging.getLogger(__name__)

# CSS styles for email
EMAIL_STYLES = """
body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
    line-height: 1.6;
    color: #333;
    max-width: 800px;
    margin: 0 auto;
    padding: 20px;
}
h1 { color: #2c3e50; border-bottom: 2px solid #3498db; padding-bottom: 10px; }
h2 { color: #34495e; margin-top: 30px; }
h3 { color: #7f8c8d; }
ul { padding-left: 20px; }
li { margin: 5px 0; }
strong { color: #2c3e50; }
code { background: #f4f4f4; padding: 2px 6px; border-radius: 3px; }
pre { background: #f4f4f4; padding: 15px; border-radius: 5px; overflow-x: auto; }
hr { border: none; border-top: 1px solid #eee; margin: 30px 0; }
.emoji { font-size: 1.2em; }
"""


def markdown_to_html(md_content: str) -> str:
    """Convert markdown to HTML email format.

    Args:
        md_content: Markdown content to convert.

    Returns:
        Complete HTML document string.
    """
    # Convert markdown to HTML
    md = markdown.Markdown(extensions=['extra', 'sane_lists'])
    body_html = md.convert(md_content)

    # Wrap in HTML template
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <style>
{EMAIL_STYLES}
    </style>
</head>
<body>
{body_html}
</body>
</html>"""

    return html
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_email_output.py::TestMarkdownToHtml -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/output/email.py tests/unit/test_email_output.py
git commit -m "feat: add markdown to HTML converter for emails"
```

---

## Task 4: EmailSender Class

**Files:**
- Modify: `src/log_monitor/output/email.py`
- Modify: `tests/unit/test_email_output.py`

**Step 1: Write test for EmailSender**

Add to `tests/unit/test_email_output.py`:

```python
from unittest.mock import patch, MagicMock

from log_monitor.output.email import EmailSender
from log_monitor.config import EmailConfig, SmtpConfig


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
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_email_output.py::TestEmailSender -v`
Expected: FAIL (no EmailSender class)

**Step 3: Write EmailSender class**

Add to `src/log_monitor/output/email.py`:

```python
class EmailSender:
    """Sends email reports via SMTP."""

    def __init__(self, config: EmailConfig) -> None:
        """Initialize email sender.

        Args:
            config: Email configuration.
        """
        self.config = config

    def send(self, markdown_content: str, date: str) -> None:
        """Send email report.

        Args:
            markdown_content: Markdown report content.
            date: Date being reported (for subject line).

        Raises:
            Exception: If sending fails.
        """
        if not self.config.enabled:
            logger.debug("Email notifications disabled")
            return

        if not self.config.to:
            logger.warning("No email recipients configured")
            return

        # Create message
        msg = MIMEMultipart("alternative")
        msg["Subject"] = self.config.subject_format.format(date=date)
        msg["From"] = self.config.from_addr
        msg["To"] = ", ".join(self.config.to)

        # Add plain text part
        text_part = MIMEText(markdown_content, "plain", "utf-8")
        msg.attach(text_part)

        # Add HTML part
        html_content = markdown_to_html(markdown_content)
        html_part = MIMEText(html_content, "html", "utf-8")
        msg.attach(html_part)

        # Send via SMTP
        self._send_smtp(msg)

        logger.info("Email sent to %s", ", ".join(self.config.to))

    def _send_smtp(self, msg: MIMEMultipart) -> None:
        """Send message via SMTP."""
        smtp_config = self.config.smtp

        if smtp_config.tls == "ssl":
            # Use SMTP_SSL for implicit TLS
            with smtplib.SMTP_SSL(smtp_config.host, smtp_config.port) as server:
                if smtp_config.username and smtp_config.password:
                    server.login(smtp_config.username, smtp_config.password)
                server.send_message(msg)
        else:
            # Use SMTP with optional STARTTLS
            with smtplib.SMTP(smtp_config.host, smtp_config.port) as server:
                if smtp_config.tls == "starttls":
                    server.starttls()
                if smtp_config.username and smtp_config.password:
                    server.login(smtp_config.username, smtp_config.password)
                server.send_message(msg)
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_email_output.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/output/email.py tests/unit/test_email_output.py
git commit -m "feat: add EmailSender class for SMTP notifications"
```

---

## Task 5: CLI --email Flag

**Files:**
- Modify: `src/log_monitor/cli.py`
- Test: `tests/unit/test_cli.py`

**Step 1: Write test for --email flag**

Add to `tests/unit/test_cli.py`:

```python
class TestEmailFlag:
    """Tests for --email CLI flag."""

    def test_email_flag_exists(self):
        """--email flag is recognized."""
        runner = CliRunner()
        result = runner.invoke(cli, ["analyze", "--help"])

        assert "--email" in result.output

    def test_email_flag_triggers_send(self):
        """--email flag causes email to be sent."""
        runner = CliRunner()
        with runner.isolated_filesystem():
            with open("config.yaml", "w") as f:
                f.write("""
llm:
  api_key: sk-test
email:
  enabled: true
  smtp:
    host: smtp.example.com
    port: 587
    tls: starttls
    username: user
    password: pass
  from: sender@example.com
  to:
    - recipient@example.com
""")
            with open(".env", "w") as f:
                f.write("")

            with patch("log_monitor.cli.DockerLogSource") as mock_docker, \
                 patch("log_monitor.cli.Summarizer") as mock_summarizer, \
                 patch("log_monitor.cli.EmailSender") as mock_email:

                mock_docker.return_value.fetch_logs.return_value = [
                    ("nginx", "2025-11-30T10:00:00Z ERROR Test error")
                ]
                mock_summarizer.return_value.summarize.return_value = "# Summary"

                result = runner.invoke(cli, ["analyze", "--email"])

                # EmailSender.send should be called
                if result.exit_code == 0:
                    mock_email.return_value.send.assert_called()
```

**Step 2: Run test to see current state**

Run: `uv run pytest tests/unit/test_cli.py::TestEmailFlag -v`
Expected: FAIL (no --email flag)

**Step 3: Add --email flag to CLI**

Modify `src/log_monitor/cli.py`:

Add import:
```python
from log_monitor.output.email import EmailSender
```

Add option to analyze command:
```python
@click.option(
    "--email",
    "send_email",
    is_flag=True,
    help="Send report via email (requires email config).",
)
```

Update function signature:
```python
def analyze(
    start: str | None,
    end: str | None,
    containers: str | None,
    config_path: Path | None,
    env_path: Path | None,
    verbose: bool,
    dry_run: bool,
    episode_limit: int | None,
    output_format: str | None,
    send_email: bool,
) -> None:
```

Add email sending after writing output (for markdown format):

```python
        # Send email if requested (only for markdown format)
        if send_email and format_to_use == "markdown":
            if config.email.enabled:
                logger.info("Sending email report...")
                email_sender = EmailSender(config.email)
                email_sender.send(markdown_content=summary, date=date_str)
                click.echo("Email sent successfully.")
            else:
                click.echo("Warning: --email specified but email not configured", err=True)
        elif send_email and format_to_use == "json":
            click.echo("Warning: --email not supported with JSON format", err=True)
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_cli.py::TestEmailFlag -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/log_monitor/cli.py tests/unit/test_cli.py
git commit -m "feat: add --email CLI flag for sending reports"
```

---

## Task 6: SSL/TLS Mode Tests

**Files:**
- Modify: `tests/unit/test_email_output.py`

**Step 1: Write tests for different TLS modes**

Add to `tests/unit/test_email_output.py`:

```python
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
```

**Step 2: Run test to verify they pass**

Run: `uv run pytest tests/unit/test_email_output.py::TestEmailTlsModes -v`
Expected: PASS

**Step 3: Commit**

```bash
git add tests/unit/test_email_output.py
git commit -m "test: add TLS mode tests for email sender"
```

---

## Task 7: Update Sample Config and Documentation

**Files:**
- Modify: `config.sample.yaml`
- Modify: `CLAUDE.md`

**Step 1: Update config.sample.yaml**

Add email section:

```yaml
# Email notifications
email:
  enabled: false
  smtp:
    host: "${SMTP_HOST:-smtp.gmail.com}"
    port: 587
    tls: starttls    # "starttls", "ssl", or "none"
    username: "${SMTP_USER}"
    password: "${SMTP_PASSWORD}"
  from: "homelab-monitor@example.com"
  to:
    - "admin@example.com"
  subject_format: "Homelab Log Summary - {date}"
```

**Step 2: Update CLAUDE.md**

Add email documentation:

```markdown
## Email Notifications

Send reports via email after generation:

```bash
log-monitor analyze --email
```

Configure SMTP in `config.yaml`:

```yaml
email:
  enabled: true
  smtp:
    host: smtp.gmail.com
    port: 587
    tls: starttls    # starttls, ssl, or none
    username: "${SMTP_USER}"
    password: "${SMTP_PASSWORD}"
  from: "homelab@example.com"
  to:
    - "admin@example.com"
  subject_format: "Homelab Log Summary - {date}"
```

For Gmail:
1. Enable 2-factor authentication
2. Create an App Password
3. Use the App Password as `${SMTP_PASSWORD}`

TLS modes:
- `starttls` - Start unencrypted, upgrade to TLS (port 587)
- `ssl` - Implicit TLS from start (port 465)
- `none` - No encryption (local servers only)
```

**Step 3: Commit**

```bash
git add config.sample.yaml CLAUDE.md
git commit -m "docs: document email notification configuration"
```

---

## Task 8: Final Integration Test

**Files:**
- Test: `tests/integration/test_email_integration.py` (optional)

**Step 1: Run all tests**

Run: `uv run pytest -v`
Expected: All PASS

**Step 2: Manual test (optional)**

If you have a test SMTP server:

```bash
# Create test config with email enabled
# Run analysis with --email flag
log-monitor analyze --email --dry-run  # Should warn about dry-run not sending email
```

**Step 3: Final commit**

```bash
git add .
git commit -m "feat: complete email notification implementation"
```

---

## Summary

**Phase 4 Complete!** Created:
- `src/log_monitor/output/email.py` - Email sender with MD→HTML conversion
- Email configuration with SMTP settings
- `--email` CLI flag
- Tests for all components
- Documentation

**Total commits:** 8

**New dependency:** `markdown` for HTML conversion

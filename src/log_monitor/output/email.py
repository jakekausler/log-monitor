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

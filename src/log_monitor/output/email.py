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

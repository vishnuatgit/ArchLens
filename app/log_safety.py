"""Make visitor-supplied values safe to write to logs.

Repository URLs, slugs and error messages can come straight from a visitor. Written to a
log as-is, a value containing a line break could forge an extra, fake log line (log
injection, CWE-117). ``clean`` escapes line breaks and every other control character and
caps the length, so each log call stays one honest line.
"""

LOG_VALUE_LIMIT = 300

# Every C0 control character, DEL, NEL and the Unicode line and paragraph separators.
_ESCAPES = {code: f"\\x{code:02x}" for code in range(0x20)}
_ESCAPES.update({0x7F: "\\x7f", 0x85: "\\x85", 0x2028: "\\u2028", 0x2029: "\\u2029"})
_ESCAPES[ord("\t")] = "\\t"


def clean(value: object, limit: int = LOG_VALUE_LIMIT) -> str:
    """Return ``value`` as a single-line, length-capped string for a log message."""
    text = str(value)
    if len(text) > limit:
        text = text[:limit] + "...[truncated]"
    # Line breaks are escaped explicitly first; translate() then covers the rest.
    text = text.replace("\r\n", "\\r\\n").replace("\n", "\\n").replace("\r", "\\r")
    return text.translate(_ESCAPES)

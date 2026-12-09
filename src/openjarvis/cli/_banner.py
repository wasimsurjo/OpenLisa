"""Startup banner — Lisa wordmark + tagline."""

from __future__ import annotations

# "Lisa" rendered in the figlet "standard" font. Stored as plain text
# (no inline Rich markup) so the backslashes in the glyphs don't collide with
# Rich's [tag] markup; colour is applied at print time via a style argument.
_WORDMARK = (
    " _     _           ",
    "| |   (_)___  __ _ ",
    "| |   | / __|/ _` |",
    "| |___| \\__ \\ (_| |",
    "|_____|_|___/\\__,_|",
)

_TAGLINE = "Personal AI, On Personal Devices"


def print_banner(quiet: bool = False) -> None:
    """Print the Lisa startup banner. No-op when quiet."""
    if quiet:
        return
    try:
        from rich.console import Console

        console = Console()
        for line in _WORDMARK:
            console.print(line, style="bold bright_blue", highlight=False, markup=False)
        console.print(f"      {_TAGLINE}", style="cyan", highlight=False, markup=False)
        console.print()
    except ImportError:
        for line in _WORDMARK:
            print(line)
        print(f"      {_TAGLINE}")
        print()

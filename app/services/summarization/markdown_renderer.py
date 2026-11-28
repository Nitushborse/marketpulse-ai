from app.schemas.summary import ConcallSummary


def _bullet_lines(items: list[str], fallback: str) -> list[str]:
    if not items:
        return [f"- {fallback}"]
    return [f"- {item}" for item in items]


def render_summary_markdown(summary: ConcallSummary) -> str:
    """Deterministically generate human-readable Markdown from a validated ConcallSummary."""
    ticker = summary.nse_symbol or summary.scrip_code or "N/A"
    source_line = (
        f"- **Exchange Source:** [{summary.source}]({summary.source_url})"
        if summary.source_url
        else f"- **Exchange Source:** {summary.source}"
    )

    lines: list[str] = [
        f"# {summary.company} ({ticker}) — {summary.quarter}",
        "",
        f"- **Call Date:** {summary.call_date or 'Not disclosed'}",
        source_line,
        f"- **Management Tone:** {summary.management_tone}",
        "",
        "## TL;DR",
        *_bullet_lines(summary.tldr, "Not disclosed in transcript."),
        "",
        "## Management Commentary",
        *_bullet_lines(summary.management_commentary, "Not disclosed in transcript."),
        "",
        "## Guidance & Outlook",
        *_bullet_lines(summary.guidance, "No explicit forward guidance provided."),
        "",
        "## Segment / Vertical Performance",
    ]

    if summary.segment_performance:
        for seg in summary.segment_performance:
            lines.append(f"- **{seg.segment}:** {seg.notes}")
    else:
        lines.append("- Not disclosed in transcript.")

    lines.extend(["", "## Key Metrics"])
    if summary.key_metrics:
        lines.extend(["| Metric | Value | Context |", "| :--- | :--- | :--- |"])
        for metric in summary.key_metrics:
            name = metric.metric.replace("|", "\\|")
            val = metric.value.replace("|", "\\|")
            ctx = metric.context.replace("|", "\\|")
            lines.append(f"| {name} | {val} | {ctx} |")
    else:
        lines.append("- No key financial figures extracted.")

    lines.extend(["", "## Notable Q&A"])
    if summary.notable_qa:
        for idx, qa in enumerate(summary.notable_qa, start=1):
            lines.append(f"{idx}. **Q ({qa.asked_by}):** {qa.question}")
            lines.append(f"   - **A:** {qa.answer}")
    else:
        lines.append("- No Q&A section captured.")

    lines.extend([
        "",
        "## Risks & Concerns",
        *_bullet_lines(summary.risks, "No specific risks flagged."),
        "",
    ])
    return "\n".join(lines)
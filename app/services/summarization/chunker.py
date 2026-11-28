def chunk_transcript(
    text: str,
    chunk_size: int = 12000,
    overlap: int = 800,
) -> list[str]:
    """Split long concall transcripts into overlapping chunks along paragraph boundaries."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    text_len = len(cleaned)

    while start < text_len:
        end = min(start + chunk_size, text_len)
        if end < text_len:
            break_pos = cleaned.rfind("\n\n", start + int(chunk_size * 0.65), end)
            if break_pos == -1:
                break_pos = cleaned.rfind("\n", start + int(chunk_size * 0.75), end)
            if break_pos != -1:
                end = break_pos

        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end >= text_len:
            break

        start = max(end - overlap, start + 1)

    return chunks
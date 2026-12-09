"""Recursive character splitting, shared by the baseline chunker and by the
structure-aware chunker for oversized paragraphs."""

DEFAULT_SEPARATORS: tuple[str, ...] = ("\n\n", "\n", ". ", "؟ ", "، ", " ", "")


def split_text(
    text: str,
    max_chars: int,
    overlap_chars: int = 0,
    separators: tuple[str, ...] = DEFAULT_SEPARATORS,
) -> list[str]:
    """Split ``text`` into pieces of at most ``max_chars`` characters.

    Tries the coarsest separator first and recurses into pieces that are
    still too long. Adjacent pieces share up to ``overlap_chars`` characters.
    """
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if not 0 <= overlap_chars < max_chars:
        raise ValueError("overlap_chars must be in [0, max_chars)")

    return _split(text, max_chars, overlap_chars, separators)


def _split(text, max_chars, overlap_chars, separators) -> list[str]:
    separator = next(s for s in separators if s == "" or s in text)
    remaining = separators[separators.index(separator) + 1 :]
    if separator == "":
        splits = list(text)
    else:
        # Keep each separator attached to the piece before it, so a period
        # at a chunk boundary is not lost.
        parts = text.split(separator)
        splits = [part + separator for part in parts[:-1]] + [parts[-1]]

    output: list[str] = []
    fitting: list[str] = []
    for split in splits:
        if len(split) <= max_chars:
            fitting.append(split)
            continue
        if fitting:
            output.extend(_merge(fitting, max_chars, overlap_chars))
            fitting = []
        output.extend(_split(split, max_chars, overlap_chars, remaining))
    if fitting:
        output.extend(_merge(fitting, max_chars, overlap_chars))

    return [piece for piece in output if piece.strip()]


def _merge(splits, max_chars, overlap_chars) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []

    for split in splits:
        if current and len("".join([*current, split]).strip()) > max_chars:
            chunks.append("".join(current).strip())
            # Drop from the front until the kept tail is a valid overlap.
            while current and (
                len("".join(current)) > overlap_chars
                or len("".join([*current, split]).strip()) > max_chars
            ):
                current.pop(0)
        current.append(split)

    if current:
        chunks.append("".join(current).strip())

    return chunks

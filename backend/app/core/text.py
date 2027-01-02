def storable(text: str) -> str:
    """Leaves out what PostgreSQL cannot store: NUL, and halves of characters. Broken PDFs contain
    them, and a website that cuts a text in the middle of an emoji sends one."""
    return text.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8")

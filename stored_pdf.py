"""Read-only access to existing PDF artifacts. Never generates or alters files."""
from pathlib import Path

def existing(path, root):
    root=Path(root).resolve();path=Path(path).resolve()
    if not path.is_relative_to(root) or path.suffix.lower()!='.pdf' or not path.is_file():
        raise FileNotFoundError('Збережений PDF не знайдено; конвертація не підтримується')
    with path.open('rb') as handle:
        if handle.read(5)!=b'%PDF-':
            raise FileNotFoundError('Збережений PDF має некоректний формат')
    return path

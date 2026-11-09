"""The user's data: CV text plus search preferences.

Stored locally in profile.json on the user's machine. Nothing is uploaded
anywhere except to the LLM provider the user picked.
"""

from __future__ import annotations

import io
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from pypdf import PdfReader

PROFILE_PATH = Path(__file__).resolve().parent.parent / "profile.json"
MAX_CV_CHARS = 12_000


@dataclass
class Profile:
    cv_text: str = ""
    location: str = "Argentina"
    remote_only: bool = True
    target_roles: list[str] = field(default_factory=list)
    seniority: str = "Junior"
    languages: str = "Español nativo, inglés intermedio"
    min_salary_usd: int | None = None
    must_avoid: list[str] = field(default_factory=list)
    notes: str = ""

    def is_complete(self) -> bool:
        return bool(self.cv_text.strip()) and bool(self.target_roles)


def load_profile(path: Path = PROFILE_PATH) -> Profile:
    if not path.exists():
        return Profile()
    data = json.loads(path.read_text(encoding="utf-8"))
    known = {k: v for k, v in data.items() if k in Profile.__dataclass_fields__}
    return Profile(**known)


def save_profile(profile: Profile, path: Path = PROFILE_PATH) -> None:
    path.write_text(json.dumps(asdict(profile), ensure_ascii=False, indent=2), encoding="utf-8")


def cv_text_from_upload(name: str, data: bytes) -> str:
    """Extract plain text from an uploaded PDF or TXT/MD file."""
    if name.lower().endswith(".pdf"):
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    else:
        text = data.decode("utf-8", errors="replace")
    text = "\n".join(line.rstrip() for line in text.splitlines() if line.strip())
    if not text:
        raise ValueError("No se pudo extraer texto del CV (¿es un PDF escaneado?).")
    return text[:MAX_CV_CHARS]

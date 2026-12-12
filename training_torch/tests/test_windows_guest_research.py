from pathlib import Path

import pytest

from training_torch import windows_guest_research as guest


def test_manifest_rejects_omitted_runtime_library_and_duplicate_path(tmp_path, monkeypatch):
    monkeypatch.setattr(guest, "SOURCE_FILES", ())
    monkeypatch.setattr(guest, "LICENSE_FILES", ())
    monkeypatch.setattr(guest, "ARTIFACTS", {})
    (tmp_path / "llama").mkdir()
    model = tmp_path / "reasoning-q8_0.gguf"
    library = tmp_path / "llama" / "ggml.dll"
    model.write_bytes(b"portable model fixture")
    library.write_bytes(b"portable dependency fixture")
    records = [f"{guest.sha256(path)}  {path.relative_to(tmp_path).as_posix()}\n" for path in (model, library)]
    manifest = tmp_path / "SHA256SUMS.txt"
    manifest.write_text(records[0], encoding="ascii")
    with pytest.raises(ValueError, match="required files: llama/ggml.dll"):
        guest.verify_bundle(Path(tmp_path))
    manifest.write_text("".join(records), encoding="ascii")
    assert guest.verify_bundle(Path(tmp_path)) == 2
    manifest.write_text("".join(records + records[:1]), encoding="ascii")
    with pytest.raises(ValueError, match="duplicate manifest"):
        guest.verify_bundle(Path(tmp_path))

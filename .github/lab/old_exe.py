"""Temporary: how was the released 1.0.0 exe built?"""
import base64, hashlib, sys
from io import BytesIO
from pathlib import Path
from report import notice
import pefile

path = Path(sys.argv[1])
pe = pefile.PE(str(path))
lines = [f"{path} {path.stat().st_size} sha256 {hashlib.sha256(path.read_bytes()).hexdigest()}"]
lines.append(f"subsystem {pe.OPTIONAL_HEADER.Subsystem} machine {pe.FILE_HEADER.Machine:#x} sections {[s.Name.rstrip(bytes(1)).decode() for s in pe.sections]}")
for info in getattr(pe, "FileInfo", None) or []:
    for entry in info:
        for table in getattr(entry, "StringTable", []):
            lines += [f"  {k.decode()} = {v.decode()}" for k, v in table.entries.items()]
icons = {}
for kind in getattr(pe, "DIRECTORY_ENTRY_RESOURCE", None).entries if hasattr(pe, "DIRECTORY_ENTRY_RESOURCE") else []:
    lines.append(f"resource type {kind.id or kind.name}: {[e.id or str(e.name) for e in kind.directory.entries]}")
    if kind.id == 3:
        for e in kind.directory.entries:
            d = e.directory.entries[0].data.struct
            icons[e.id] = pe.get_data(d.OffsetToData, d.Size)
lines.append(f"icon images: {[(k, len(v), v[:4] == bytes([137, 80, 78, 71])) for k, v in icons.items()]}")
try:
    from PyInstaller.archive.readers import CArchiveReader
    toc = CArchiveReader(str(path)).toc
    lines.append(f"PyInstaller archive, {len(toc)} entries")
    lines.append(" ".join(n for n in toc if n.lower().endswith("dll") and ("python" in n.lower() or "qt6" in n.lower() or "opengl" in n.lower())))
    lines.append("winrt: " + " ".join(n for n in toc if "winrt" in n.lower())[:900])
    lines.append("top: " + " ".join(sorted({n.replace("\\", "/").split("/")[0] for n in toc}))[:900])
except Exception as error:
    lines.append(f"not a PyInstaller archive: {error!r}")
notice(sys.argv[2], "\n".join(lines))
try:
    from PIL import Image
    best = max(icons.values(), key=len)
    image = Image.open(BytesIO(best)) if best[:4] == bytes([137, 80, 78, 71]) else None
    if image is None:
        import struct
        header = struct.unpack("<IiiHH", best[:16])
        ico = struct.pack("<HHHBBBBHHII", 0, 1, 1, min(header[1], 255), min(header[2] // 2, 255), 0, 0, 1, header[4], len(best), 22) + best
        image = Image.open(BytesIO(ico))
    size = image.size
    image = image.convert("RGBA").resize((64, 64))
    out = BytesIO(); image.save(out, "PNG", optimize=True)
    notice(sys.argv[2] + " icon " + str(size), base64.b64encode(out.getvalue()).decode())
except Exception as error:
    notice(sys.argv[2] + " icon", repr(error), "warning")

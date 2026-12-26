"""Stage a Windows 10/11 x64 folder. Never remove files from the input."""
import re
import shutil
from pathlib import Path

def excluded(name):
    return bool(re.fullmatch(r"(?:api-ms-win-.+|ucrtbase|msvcp140[^.]*|vcruntime140[^.]*)\.dll",name,re.I))

def stage(raw,target,overlay):
    raw=Path(raw).resolve(strict=True)
    target=Path(target).resolve()
    overlay=Path(overlay).resolve(strict=True)
    if target.exists() or target.is_relative_to(raw) or target.is_relative_to(overlay):
        raise ValueError("Choose a new directory outside both input folders")
    if (raw/"data").exists() or not (raw/"Godot-Lantern.exe").is_file():
        raise ValueError("Use only a fresh build without application data")
    removed=[]
    for base in (raw,overlay):
        for path in sorted(base.rglob("*")):
            rel=path.relative_to(base)
            if path.is_symlink() or (hasattr(path,"is_junction") and path.is_junction()):
                raise ValueError("Unexpected link in build")
            if not path.is_file():
                continue
            if excluded(path.name):
                removed.append(rel.as_posix())
                continue
            if path.suffix.lower() in {".db",".log",".save",".pdb",".pck",".pyc",".env",".tsv"}:
                raise ValueError("Unexpected build artifact: "+rel.as_posix())
            if base==overlay and rel.name.endswith(".md.in"):
                rel=rel.with_suffix("")
            dest=target/rel
            if base==overlay and rel.parts[0]=="licenses" and dest.is_file():
                continue
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(path,dest)
    return removed

if __name__=="__main__":
    import sys
    if len(sys.argv)!=3:
        raise SystemExit("Usage: python scripts/stage_windows.py INPUT OUTPUT")
    print("Excluded runtime files:",len(stage(*sys.argv[1:],Path(__file__).resolve().parents[1]/"packaging/windows")))

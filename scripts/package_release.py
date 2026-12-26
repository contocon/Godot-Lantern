"""Build a reviewed local Windows release. No upload, editable install or skip option."""
import argparse
import datetime
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "scripts"))
from locked_env import clean_env, load_lock, safe_path
from release_checks import (archive, check_private, digest, exact, hashes, manifest,
                            nameset, require, verify_app, verify_archive)

TOOLS = ROOT / ".release-tools"
QT = TOOLS / "Qt-6.12.1-source-archives.zip"
QT_HASH = "2774b107165d95e814c2638fc981705c0b390fb9f583b2cb335e5882f788fac7"
LICENSE_HASH = "f05f0b2c6e7c03fcec1551b6b5068427f231ce70db4e4c4cf586a9c802db9d4c"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
PREFIX = "Godot-Lantern-" + VERSION + "-beta-mitnc-"


def command(args, folder, log, env):
    with log.open("xb") as output:
        result = subprocess.run(args, cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                stdout=output, stderr=subprocess.STDOUT, check=False)
    require(result.returncode == 0, "请查看本地日志 " + str(log.relative_to(ROOT)))


def git(*args):
    git_exe = Path(os.environ["ProgramFiles"]) / "Git/cmd/git.exe"
    system = os.environ["SystemRoot"]
    return subprocess.check_output(
        [str(git_exe), "-c", "core.fsmonitor=false", "-c", "core.hooksPath=NUL", *args],
        cwd=ROOT, env={"SYSTEMROOT": system, "PATH": str(Path(system) / "System32"),
                       "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                       "GIT_NO_REPLACE_OBJECTS": "1", "GIT_TERMINAL_PROMPT": "0"},
        stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def check_head(reviewed):
    require(re.fullmatch("[0-9a-f]{40}", reviewed)
            and git("rev-parse", "--verify", "HEAD").decode().strip() == reviewed, "请核对已审查的完整提交号")
    require(not git("status", "--porcelain=v1", "-z", "--untracked-files=all",
                    "--ignore-submodules=none"), "请先审查并提交本地改动，或在新的干净工作树打包")


def checkout(reviewed, src):
    check_head(reviewed)
    entries = git("ls-tree", "-r", "-z", reviewed).split(b"\0")[:-1]
    require(all(e.startswith(b"100644 blob ") for e in entries), "Only regular tracked files are allowed")
    names = nameset([e.split(b"\t", 1)[1].decode() for e in entries])
    # Extract immutable Git content. Ignore working files, editor caches and filters.
    with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", reviewed))) as z:
        require(names == nameset(i.filename for i in z.infolist() if not i.is_dir()), "Unexpected Git archive")
        approved = z.read("installer/release-files.txt").decode("utf8").splitlines()
        require(sorted(names) == approved, "请人工复核源码清单 installer/release-files.txt")
        for name in approved:
            rel = Path(name)
            require(rel.suffix.lower() not in {".exe", ".dll", ".env", ".log", ".zip", ".db", ".pck",
                    ".save", ".pyc", ".pdb", ".tsv", ".pem", ".key"} and not
                    set(rel.parts).intersection({"data", ".git", ".venv", ".godot", "__pycache__", "bin", "obj"}),
                    "Refusing " + name)
            path = src / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(z.read(name))
            check_private(path, ROOT)
    require(digest(src / "LICENSE") == LICENSE_HASH, "MITNC-1.0 mismatch")
    require(re.fullmatch(r"\d+\.\d+\.\d+", VERSION)
            and tomllib.loads((src / "pyproject.toml").read_text("utf8"))["project"]["version"] == VERSION,
            "Invalid version")
    return hashes(src)


def compiler(src, work):
    # Copy only the reviewed compiler and language files. Never load adjacent extras.
    locked = manifest(src / "installer/inno.sha256")
    folder = work / "compiler"
    for name, expected in locked.items():
        source, dst = safe_path(TOOLS / "Inno" / name), folder / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dst)
        require(digest(dst) == expected, "Inno Setup mismatch: " + name)
    exact(hashes(folder), locked, "Inno Setup")
    return folder / "ISCC.exe"


def build_env(work):
    names = ("SYSTEMROOT WINDIR SYSTEMDRIVE COMSPEC PROGRAMFILES PROGRAMFILES(X86) PROGRAMW6432 "
             "PROGRAMDATA PATHEXT PROCESSOR_ARCHITECTURE NUMBER_OF_PROCESSORS").split()
    env = {k: v for k, v in os.environ.items() if k.upper() in names}
    for name in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "TMP", "TEMP"):
        env[name] = str(work)
    pwsh = Path(os.environ["ProgramFiles"]) / "PowerShell/7/pwsh.exe"
    if not pwsh.is_file():
        pwsh = Path(shutil.which("pwsh.exe") or "")
        require(pwsh.is_absolute() and digest(pwsh) ==
                "2a6769a3330dc1084d0154bfde7d164ab750ca7f700f313f9d417c1be78b2233",
                "PowerShell 7 required under Program Files")
    env["PATH"] = os.pathsep.join(map(str, (pwsh.parent, Path(env["SYSTEMROOT"]) / "System32", env["SYSTEMROOT"])))
    env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", QT_QPA_PLATFORM="offscreen",
               POWERSHELL_TELEMETRY_OPTOUT="1", DOTNET_CLI_TELEMETRY_OPTOUT="1")
    return env, pwsh


def install_exe(src, app, out, work, env, iscc):
    agreement = work / "agreement.txt"
    agreement.write_text("提灯 Godot Lantern  " + VERSION +
        " Beta\n\n请阅读下列条款。提灯和 Beacon 采用 MITNC-1.0。Qt、PySide6、Shiboken6 采用 LGPLv3，"
        "各第三方组件保留其原许可，允许修改、替换、重新链接及为调试修改进行逆向分析。"
        "配套源码和重组说明可从同一下载目录免费获取。\n\n" +
        (app / "WINDOWS-TERMS.txt").read_text("utf-8-sig") + "\n\n" +
        (app / "LICENSE").read_text("utf8"), encoding="utf-8-sig")
    command([str(iscc), "/Q", "/O"+str(out), "/DVersion="+VERSION, "/DPayload="+str(app),
             "/DAgreement="+str(agreement), str(src/"installer/setup.iss")],src,work/"compiler.log",env)
    exe=out/(PREFIX+"Setup.exe")
    require(exe.is_file() and exe.stat().st_size>10000000, "安装程序生成异常")
    check_private(exe, ROOT)
    return exe


def page_files(src, app, out, setup, portable, appsource):
    print("[5/6] 生成下载页和配套源码",flush=True)
    helper=(src/"installer/Start-Setup.cmd.in").read_text("ascii").replace("@@SETUP",setup.name)
    (out/"Start-Setup.cmd").write_text(helper, encoding="ascii",newline="\r\n")
    shutil.copyfile(QT,out/QT.name)
    shutil.copyfile(app/"LICENSE",out/"MITNC-1.0.txt")
    shutil.copyfile(app/"WINDOWS-TERMS.txt",out/"WINDOWS-TERMS.txt")
    page=(src/"installer/index.html.in").read_text("utf8")
    def size(f):
        return f"{f.stat().st_size/(1024**2):.1f} MiB"
    values={"VERSION":VERSION,"SETUP":setup.name,"SIZE":size(setup),"PORTABLE":portable.name,
            "ZIP_SIZE":size(portable),"SOURCE":appsource.name,"SRC_SIZE":size(appsource),"QT_SIZE":size(QT),
            "TERMS":(out/"WINDOWS-TERMS.txt").read_text("utf-8-sig").split("Additional Conditions",1)[1]}
    values["TERMS"]="Additional Conditions"+values["TERMS"]
    for key,val in values.items():
        page=page.replace("@@"+key,html.escape(val))
    require("@@" not in page,"下载页缺少参数")
    (out/"index.html").write_text(page,encoding="utf8")


def run(args):
    require(sys.flags.isolated and sys.flags.no_site and sys.version_info[:2] == (3, 13),
            "Use CPython 3.13 with -I -S")
    clean_env(ROOT)  # Reject caller pip overrides before constructing the child environment.
    check_head(args.reviewed)
    base = safe_path(ROOT / "build", missing=True)
    base.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="r-", dir=base))
    print("[1/6] 核对 Git 快照、许可、编译器及源码清单", work.relative_to(ROOT), flush=True)
    out = work / "output"
    out.mkdir()
    src = work / "Godot-Lantern"
    sources = checkout(args.reviewed, src)
    env, pwsh = build_env(work)
    iscc = compiler(src, work)
    require(digest(safe_path(QT)) == QT_HASH, "Qt source mismatch")
    appsource = out / (PREFIX + "source.zip")
    source_entries = archive(src, appsource, sources)
    print("[2/6] 新建环境，验证 wheel 并离线安装", flush=True)
    venv = work / "venv"
    setup_env = [sys.executable, "-I", "-S", "-X", "utf8", str(src / "scripts/locked_env.py"),
                 "--dest", str(venv)]
    if args.wheelhouse:
        setup_env.extend(["--wheelhouse", str(safe_path(args.wheelhouse))])
    command(setup_env, src, work / "dependencies.log", env)
    print("[3/6] 运行完整测试并从源码构建", flush=True)
    command([str(pwsh), "-NoProfile", "-NonInteractive", "-File", str(src / "scripts/build.ps1"),
             "-PythonHome", str(venv), "-SkipInstall", "-StageOnly"], src, work / "build.log", env)
    stage, = (src / "build").glob("stage-*")
    app = stage / "filtered/Godot-Lantern"
    shutil.copyfile(stage / "lantern.ico", src / "build/lantern.ico")
    print("[4/6] 逐项核对依赖、许可、SBOM 和便携包", flush=True)
    exact({name: digest(src / name) for name in sources}, sources, "Source after build")
    payload = verify_app(src, app, ROOT, venv)
    portable = out / (PREFIX + "Portable.zip")
    portable_entries = archive(app, portable, payload)
    setup = install_exe(src, app, out, work, env, iscc)
    exact(hashes(app), payload, "Installer input")
    page_files(src, app, out, setup, portable, appsource)
    print("[6/6] 核对两个 ZIP、构建记录和校验值", flush=True)
    verify_archive(appsource, source_entries)
    verify_archive(portable, portable_entries)
    sums = hashes(out)
    require(set(sums) == {appsource.name, portable.name, setup.name, "Start-Setup.cmd", QT.name,
                          "index.html", "WINDOWS-TERMS.txt", "MITNC-1.0.txt"} and sums[QT.name] == QT_HASH,
            "Unexpected release set")
    lock = src / "requirements/windows-py313.lock"
    stamp = datetime.datetime.now(datetime.timezone.utc)
    record = {"version": VERSION, "commit": args.reviewed, "utc": stamp.isoformat(),
              "python": sys.version.split()[0], "python_sha256": digest(Path(sys._base_executable)),
              "powershell_sha256": digest(pwsh), "inno": "7.1.1", "iscc_sha256": digest(iscc),
              "dependencies": {k: row[0] for k, row in load_lock(lock).items()},
              "lock_sha256": digest(lock), "source_manifest_sha256": digest(src / "installer/release-files.txt"),
              "runtime_manifest_sha256": digest(src / "installer/runtime.sha256"),
              "payload_files": len(payload), "files": sums.copy()}
    report = out / "BUILD.json"
    report.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf8")
    check_private(report, ROOT)
    sums[report.name] = digest(report)
    listing = out / "SHA256SUMS.txt"
    listing.write_text("".join(f"{h}  {n}\n" for n, h in sorted(sums.items())), encoding="utf8")
    approved = manifest(listing)
    exact(approved, sums, "Checksums")
    exact(hashes(out), {**approved, listing.name: digest(listing)}, "Final output")
    check_head(args.reviewed)
    dest = safe_path(ROOT / "releases" / stamp.strftime("%Y%m%dT%H%M%SZ"), missing=True)
    dest.parent.mkdir(exist_ok=True)
    require(not dest.exists(), "Release destination already exists")
    out.rename(dest)
    print("已完成", dest.relative_to(ROOT), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--reviewed", required=True, help="Full SHA of reviewed, clean local HEAD")
    parser.add_argument("--wheelhouse", type=Path, help="Use only the exact reviewed wheels here, offline")
    try:
        run(parser.parse_args())
    except (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        sys.exit("打包失败 " + (str(exc) if isinstance(exc, ValueError) else type(exc).__name__))


if __name__ == "__main__":
    main()

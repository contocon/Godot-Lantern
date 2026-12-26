"""Build an isolated Windows release from the local project. No upload step."""
from pathlib import Path
import datetime
import hashlib
import html
import importlib.metadata as metadata
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile

from stage_windows import excluded

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".release-tools"
ISCC = TOOLS / "Inno/ISCC.exe"
QT = TOOLS / "Qt-6.12.1-source-archives.zip"
PROBE = TOOLS / "LanternProbe.dll"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
PREFIX = "Godot-Lantern-" + VERSION + "-beta-mitnc-"


def require(expr, message):
    if not expr:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inputs():
    require(re.fullmatch(r"\d+\.\d+\.\d+", VERSION), "版本号格式有误")
    require(sys.version_info[:2] == (3, 13), "请使用 Python 3.13")
    require(Path(sys.prefix).resolve() == (ROOT / ".venv").resolve(), "请按 PACKAGING.md 配置 .venv")
    for name, v in [("PySide6-Essentials", "6.12.1"), ("shiboken6", "6.12.1"), ("pyinstaller", "6.22.3")]:
        require(metadata.version(name) == v, "请复核依赖版本和许可证 " + name)
    for f, h in [
        (ISCC, "e0f9f1dc32032650c6629f6dee41eb6d20ba140e4e3c07c25d8a24f9ba781644"),
        (QT, "2774b107165d95e814c2638fc981705c0b390fb9f583b2cb335e5882f788fac7"),
        (PROBE, "233aa0bd3e10b1ba50219e809762c0284633c181cf2c7a7aea589b9a6d4c1a32"),
        (ROOT / "LICENSE", "44ca120161f46456e3d9b2138e90906c4abd4cd3cb8a70d68bd72a4dcfe873fa"),
    ]:
        require(f.is_file() and digest(f) == h, "文件缺失或校验失败 " + f.name)


def checked_source():
    listing = ROOT / "installer/release-files.txt"
    names = listing.read_text("utf8").splitlines()
    require(names == sorted(set(names)), "源码清单应排序且无重复")
    for name in names:
        p = ROOT / name
        require(p.resolve() == p and p.is_file() and p.is_relative_to(ROOT)
                and "\\" not in name and ":" not in name and ".." not in p.parts,
                "请复核源码清单 " + name)
        require(p.suffix.lower() not in {".exe", ".dll", ".env", ".log", ".zip", ".db", ".pck", ".save", ".pyc", ".pdb"},
                "禁止包含该文件 " + name)
        check_private(p)
    for folder in ["src", "probes", "assets", "docs", "examples", "tests", "packaging", "installer", "scripts"]:
        for path in (ROOT / folder).rglob("*"):
            if any(x in path.parts for x in ("__pycache__", ".godot", "obj", "bin")) or any(x.endswith(".egg-info") for x in path.parts) or path.suffix == ".pyc":
                continue
            if path.is_file():
                require(path.relative_to(ROOT).as_posix() in names, "请审核并更新源码白名单 " + path.name)
    return names


def check_private(path):
    data = path.read_bytes()
    secret = rb"(?i)(?:gh[pousr]_[\w-]{30,}|github_pat_[\w-]{30,}|sk-[\w-]{32,}|AIza[\w-]{32}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|https?://[^\s/:]+:[^\s/@]+@[^\s/]+|[a-z]:[\\/]users[\\/][^\s/\\]+[\\/])"
    for v in (os.environ.get("USERPROFILE"), str(ROOT), str(ROOT.parent)):
        if v:
            for enc in ("utf8", "utf-16-le"):
                require(v.encode(enc).lower() not in data.lower(), "发现本地路径 " + path.name)
    if path.suffix.lower() not in {".exe", ".dll", ".pyd", ".png", ".qm", ".zip"}:
        # The synthetic redaction fixture is the only allowed sample local path.
        clean = data.replace(b"C:\\Users\\private\\file", b"[fixture]") if path.name == "test_service.py" else data
        require(not re.search(secret, clean), "请检查敏感模式 " + path.name)


def command(args, folder, log, env):
    with log.open("wb") as output:
        r = subprocess.run(args, cwd=folder, env=env, stdout=output, stderr=subprocess.STDOUT, check=False)
    require(r.returncode == 0, "未完成，请查看本地日志 " + str(log.relative_to(ROOT)))


def archive(folder, output):
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                require(f.resolve()==f and not f.is_symlink(), "目录含链接")
                z.write(f, f.relative_to(folder.parent).as_posix())
    with zipfile.ZipFile(output) as z:
        require(z.testzip() is None, "ZIP 校验异常")


def prepare_app(src, work, env):
    target = work / "payload/Godot-Lantern"
    target.parent.mkdir()
    command(["pwsh", "-NoProfile", "-File", str(src / "scripts/build.ps1"), "-SkipInstall",
             "-PythonHome", sys.prefix, "-ReleaseStage", str(target)], src, work / "build.log", env)
    files = sorted(p for p in (src/"probes/sts2").iterdir() if p.is_file())
    require(hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest() ==
            "79b5167a2d225fa90d39d02cbec6bf6eeac288689ba691801a9ed0708e63c1ba",
            "探针源文件已变更，请重新编译并核对 DLL")
    shutil.copyfile(PROBE, target / "probes/sts2/LanternProbe.dll")
    return target


def verify_app(src, app):
    for name in ("Godot-Lantern.exe", "probes/lantern_probe.gd", "probes/sts2/LanternProbe.dll",
                 "licenses/Python.txt", "licenses/LGPL-3.0-only.txt", "licenses/GPL-3.0-only.txt",
                 "qt-python-mesa/README.md", "licenses/Qt-6.12.1/README.md", "licenses/INNO-LICENSE.txt",
                 "RELINK.md", "WINDOWS-TERMS.txt", "_internal/python313.dll", "_internal/PySide6/Qt6Core.dll"):
        require((app/name).is_file(), "缺少组件 " + name)
    require(digest(src/"LICENSE")==digest(app/"LICENSE"), "授权不一致")
    for p in app.rglob("*"):
        if p.is_file():
            require(not excluded(p.name) and "data" not in p.relative_to(app).parts, "意外运行库或用户数据")
            check_private(p)


def install_exe(src, app, out, work, env):
    agreement = work / "agreement.txt"
    agreement.write_text("提灯 Godot Lantern  " + VERSION +
        " Beta\n\n请阅读下列条款。提灯和 Beacon 采用 MITNC-1.0。Qt、PySide6、Shiboken6 采用 LGPLv3，"
        "各第三方组件保留其原许可，允许修改、替换、重新链接及为调试修改进行逆向分析。"
        "配套源码和重组说明可从同一下载目录免费获取。\n\n" +
        (app / "WINDOWS-TERMS.txt").read_text("utf-8-sig") + "\n\n" +
        (app / "LICENSE").read_text("utf8"), encoding="utf-8-sig")
    command([str(ISCC), "/Q", "/O"+str(out), "/DVersion="+VERSION, "/DPayload="+str(app),
             "/DAgreement="+str(agreement), str(src/"installer/setup.iss")],src,work/"compiler.log",env)
    exe=out/(PREFIX+"Setup.exe")
    require(exe.is_file() and exe.stat().st_size>10000000, "安装程序生成异常")
    check_private(exe)
    return exe


def main():
    print("[1/6] 核对环境、授权、发布清单和依赖", flush=True)
    inputs()
    names = checked_source()
    (ROOT/"build").mkdir(exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix="r-",dir=ROOT/"build"))
    out=work/"output"
    out.mkdir()
    src=work/"Godot-Lantern"
    for name in names:
        (src/name).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/name,src/name)
    env = {k:v for k,v in os.environ.items() if k.upper() in
           "SYSTEMROOT WINDIR PATH SYSTEMDRIVE COMSPEC PROGRAMDATA PROGRAMFILES PROGRAMFILES(X86) PROGRAMW6432 PATHEXT USERPROFILE APPDATA LOCALAPPDATA PROCESSOR_ARCHITECTURE NUMBER_OF_PROCESSORS".split()}
    env.update(TEMP=str(work),TMP=str(work),PYTHONUTF8="1",PYTHONIOENCODING="utf-8",QT_QPA_PLATFORM="offscreen")
    appsource=out/(PREFIX+"source.zip")
    archive(src,appsource)
    print("[2/6] 运行回归测试，构建 Windows 程序。日志位于",work.relative_to(ROOT),flush=True)
    app=prepare_app(src, work, env)
    print("[3/6] 检查许可证、探针、运行库与隐私",flush=True)
    verify_app(src,app)
    print("[4/6] 生成便携版及中文安装程序",flush=True)
    portable=out/(PREFIX+"Portable.zip")
    archive(app,portable)
    setup=install_exe(src,app,out,work,env)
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
    print("[6/6] 校验文件与 SHA-256",flush=True)
    sums={f.name:digest(f) for f in sorted(out.iterdir())}
    require(sums[QT.name]==digest(QT),"Qt 源码校验失败")
    (out/"SHA256SUMS.txt").write_text("".join(f"{h}  {n}\n" for n,h in sums.items()), encoding="utf8")
    dest=ROOT/"releases"/datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest.parent.mkdir(exist_ok=True)
    require(not dest.exists(),"请稍后重试")
    out.rename(dest)
    print("已完成", dest.relative_to(ROOT),flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception as err:
        print("打包失败", str(err),flush=True)
        sys.exit(1)

# Windows 安装与打包

## 使用

Windows 10/11 x64。运行安装包，阅读条款，选择可写空目录。更新前退出提灯、备份 data，选择原安装目录。运行安装目录中的 unins000.exe 卸载，保留 data。便携版完整解压到新目录，双击 Godot-Lantern.exe。若默认临时目录拒绝访问，可把 Start-Setup.cmd 与原名安装包放在同一可写的个人目录，核验后双击脚本。此设置限当次启动及其子进程。

## 维护者

1. 从审核过的 Git 提交构建。核对 Git for Windows、Python.org CPython 3.13 x64 和 PowerShell 7 的来源，使用常规 Program Files 安装位置。当前运行库基线为 [CPython 3.13.17 x64](https://www.nuget.org/packages/python/3.13.17)，详见[工具校验记录](docs/dependencies.md)。更换补丁版本、依赖或编译器涉及新二进制时，先审查来源、签名、对应源码与许可，独立更新固定清单。发行轮次禁止自动重算清单。
2. 在项目根目录创建 .release-tools。将核验过的 [Inno Setup 7.1.1 x64](https://github.com/jrsoftware/issrc/releases/tag/is-7_1_1) 编译环境放入 Inno 子目录，包含 ISCC.exe、简体中文语言和相应运行文件。将同版 Qt-6.12.1-source-archives.zip 放在 .release-tools 根目录。可选的 wheels 子目录只放 [16 个已核验文件](requirements/windows-py313.lock)。编译器和 Qt 源码摘要见 installer/inno.sha256 与 scripts/package_release.py。
3. 执行 [README 的构建命令](README.zh-CN.md)。发行入口需要已审查的完整提交号，拒绝脏树和跳过安装。每次从 Git 导出源文件，用全新环境验证依赖并运行完整测试。从源码构建，不复用开发版、PR 产物或缓存。源码允许清单为 installer/release-files.txt，新增路径按 UTF-8 字典序人工审核。Windows 运行库逐项对照 installer/runtime.sha256，基础库另核对目录、CRC 和成品摘要。探针目录仅分发 probes/lantern_probe.gd 与 probes/README.md。
4. 开发者界面需要 .NET Framework 4.8 和项目 .venv。在已准备依赖的开发目录执行下列命令，核对当前提交后记录审核结果。每次新提交需要重新审查。启动工具后点「一键打包」。工具只读取 .venv 中的启动解释器，仍会建立新发行环境。

~~~powershell
New-Item -ItemType Directory -Force build
.venv\Scripts\python.exe -I scripts/icon.py
pwsh -NoProfile -File scripts/pack-ui/build.ps1
git show --stat HEAD
git rev-parse HEAD | Set-Content -Encoding ascii .release-tools/reviewed.txt
.\Lantern-Pack.exe
~~~

成功后在 releases 下创建 UTC 时间目录，包含安装程序、便携包、同版源码、Qt 对应源码、条款、页面、BUILD.json 和 SHA256SUMS.txt。失败只留本地 build 记录。检查 dependencies.log、build.log 或 compiler.log。使用可信脚本验包，保留完整分发目录。脚本本身不发布。提交前参阅[维护清单](docs/maintenance.md)、[更新依赖](docs/dependencies.md)、[重组说明](RELINK.md)和[第三方许可](THIRD_PARTY.md)。

## 变更记录

2026-12-27 · Codex 增加 Git 快照审核、隔离安装、精确依赖锁、源码与运行库清单、安装器核验和独立验包。开发构建与正式构建分离，旧 dist 和上次成功目录保留。

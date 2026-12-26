# Windows 安装与本地打包

## 使用提灯

在 64 位 Windows 10/11 上双击 Setup.exe，阅读条款，选择一个自己可写的空目录。可选桌面快捷方式，结束时可直接启动。无需另装 Python。也可完整解压 Portable.zip，在解压目录中运行 Godot-Lantern.exe。

安装版更新时先退出提灯，重新选择由安装器建立的原目录。便携版请解压到新目录。安装版可从程序目录运行 unins000.exe 卸载，保留 data 与自行添加的文件。卸载后再次安装请选择空目录。保管好 data 内的本地工程记录。

若默认临时目录拒绝访问，把 Start-Setup.cmd 和原名安装包放在同一可写的个人目录，双击脚本重试。此设置限当次启动及其子进程。请仅从可信来源获取配套文件。

## 维护者打包

在已配置的开发目录双击 Lantern-Pack.exe，点击打包。也可运行 .venv\Scripts\python.exe -u scripts\package_release.py。产物位于 releases 下按时间命名的新目录，失败时在 build 下查看对应的 build.log 或 compiler.log。请保留完整的下载目录，包括第三方源码、条款、下载页和校验文件。打包器只写本地文件。

首次配置需用 64 位 Windows、Python 3.13、PowerShell 7、.NET Framework 4.8 和匹配的依赖。先在源码根目录运行以下命令。

~~~powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
New-Item -ItemType Directory -Force build
.venv\Scripts\python.exe scripts\icon.py
pwsh -NoProfile -File scripts\pack-ui\build.ps1
~~~

在根目录另备 .release-tools。将 [Inno Setup 7.1.1 x64](https://github.com/jrsoftware/issrc/releases/tag/is-7_1_1) 的完整编译环境放入 Inno 子目录，确保 Inno\ISCC.exe 和简体中文语言文件可用。将同版 Qt-6.12.1-source-archives.zip 和同版便携包 probes\sts2 中的 LanternProbe.dll 放在 .release-tools 根目录。版本及完整性见 scripts/package_release.py。重编探针时按 probes/sts2 说明操作，并复核源码与 DLL 摘要。

新增文件需更新 installer/release-files.txt。升级 Python、Qt、探针或编译器时同步审核许可、源码包、依赖版本与校验值。重组与第三方许可见 RELINK.md、THIRD_PARTY.md、installer/INNO-LICENSE.txt。提交前复核输出和本机路径，开发环境、缓存、日志和打包器留在本地。

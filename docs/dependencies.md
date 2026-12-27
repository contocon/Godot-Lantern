# Windows 发行依赖与可选探针

开发环境及用户版安装见 [README](../README.zh-CN.md)。开发支持范围由 pyproject.toml 指定。发行环境采用 Windows x64、CPython 3.13，仅使用普通 x64 构建。请先在无凭据的干净系统上验证 CPython 的来源与签名，从经过审查的提交运行脚本。

## 0.4.2 Beta 的构建环境

2026-12-27 · 使用 [Python 官方 NuGet 分发](https://www.nuget.org/packages/python/3.13.17) 的常规 x64 解释器，CPython 3.13.17 自带 pip 26.2.2。下载文件 python.3.13.17.nupkg 的 SHA-256 为 dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5。用 dotnet nuget verify 检查仓库签名，用 Get-AuthenticodeSignature 检查 python.exe 和 python313.dll 的 Python Software Foundation 签名。解压后用 tools 目录下的 python.exe 替换下文的 py -3.13，发行打包同样使用该解释器。

对照 NuGet 包内容复核 21 个 Python 运行库文件，20 个摘要有更新。按 5aece38 版本的核对规则检查 PyPI 元数据和本地文件摘要，保留 16 个 wheel，包括 pip 26.3.1。构建图标改用已有的 Qt 和 Python 标准库，移除 Pillow。Python 条款及相关组件声明见 [Windows 运行库说明](../packaging/windows/RUNTIME-NOTICES.md)。

## 从锁文件准备全新环境

在源码根目录打开 PowerShell 7，使用受信任的 Python 启动器。下面两条命令任选其一，输出目录必须尚未创建。

~~~powershell
py -3.13 -I scripts/locked_env.py --dest .venv
py -3.13 -I scripts/locked_env.py --dest .venv --wheelhouse D:\reviewed\wheels
~~~

第一条从 [PyPI 官方索引](https://pypi.org/simple/) 下载已批准的 wheel。第二条完全离线，目录中只允许锁列出的原名文件。请核对命令返回 0、pip check 成功及最终包清单匹配。失败时换一个新目录重新准备，不复用半成品。发行入口会另建自己的环境。

[锁文件](../requirements/windows-py313.lock) 固定每个项目、版本、文件名和文件字节的 SHA-256，覆盖运行、测试、PyInstaller、setuptools 后端及其传递依赖。首版于 2026-12-27 在 CPython 3.13.0 自带 pip 24.2 上下载，使用仓库内 scripts/review_wheels.py 和 PyPI 的版本 JSON 逐个核对文件名、大小、上传来源、撤回状态及哈希。当时的 17 个 wheel 中包含 pip 26.3.1。核验版本元数据和文件摘要之后仍需审查代码来源及信任变更。

准备环境时，CPython 自带的 ensurepip 为新环境提供初始 pip。脚本排除用户站点和非必要环境变量，将 pip 配置指向系统空设备，禁用缓存、交互、密钥环与自动版本检查，拒绝外加索引、链接、可信主机、约束和目标覆盖。下载和安装都要求哈希与二进制，关闭依赖自动扩展。安装时仅访问经核验的临时 wheel 目录，并复核最终清单及依赖闭包。项目源码由发行入口直接从 src 构建。可参考 [pip 安全安装](https://pip.pypa.io/en/stable/topics/secure-installs/) 与 [pip 配置](https://pip.pypa.io/en/stable/topics/configuration/)。

## 人工更新

1. 在隔离环境核对上游项目、发布说明、维护者变化、兼容性、许可证、已知风险、构建后端及新引入的依赖。只从受信任的基线读取旧锁，不导入外部补丁、运行安装钩子或加载编辑器配置。
2. 用全新 PowerShell 会话和可信的 CPython 3.13 x64 建立候选清单。每条外部命令失败时停止。按需要把下方 Windows 盘符替换为个人可写的本地盘符。

~~~powershell
$ErrorActionPreference = 'Stop'
$review = Join-Path 'D:\' ('lantern-review-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $review | Out-Null
$env:PIP_CONFIG_FILE = 'nul'
py -3.13 -I -m venv "$review\tool"
if ($LASTEXITCODE) { throw 'venv' }
Get-Content requirements/windows-py313.lock |
    Where-Object { $_ -and !$_.StartsWith('#') } |
    ForEach-Object { ($_ -split ' --hash=')[0] } |
    Set-Content -Encoding ascii "$review\versions.in"
~~~

3. 手工修改 versions.in 中已批准变更的版本。检查 pyproject.toml、平台标记和全部传递依赖是否一致，去掉无需保留的旧传递依赖。以下步骤只用于维护者审核新文件。允许下载候选 wheel，禁止执行候选包。生成工具不参与发行构建。

~~~powershell
& "$review\tool\Scripts\python.exe" -I -m pip --isolated --disable-pip-version-check --no-cache-dir --no-input --keyring-provider disabled download --index-url https://pypi.org/simple/ --only-binary=:all: -r "$review\versions.in" -d "$review\wheels"
if ($LASTEXITCODE) { throw 'download' }
$rows = py -3.13 -I scripts/review_wheels.py "$review\wheels"
if ($LASTEXITCODE) { throw 'review' }
[IO.File]::WriteAllText("$review\candidate.lock", ($rows -join [char]10) + [char]10, [Text.Encoding]::ASCII)
git diff --no-index -- requirements/windows-py313.lock "$review\candidate.lock"
~~~

4. git diff 的退出码 1 表示存在差异。逐项复查新增、删除、平台、哈希及许可证变化，并从上游核对摘要。审核通过后才将候选锁作为独立改动纳入仓库，同步项目声明、工具版本核验、第三方材料、配套源码与 SBOM。若存在未知来源、撤回或校验失败，保留旧锁。
5. 重新执行上文两条准备命令，分别使用新目录。再运行完整测试与独立发行构建，核验 ZIP、校验文件和对应源码。变更记录写明所用 CPython、初始 pip、审查工具提交及所核对的版本。

## 可选 STS2 探针

通用构建使用探针源文件。仅在本人明确选择可信的 Windows v0.113.0 测试副本后编译，无需将游戏文件放进仓库。使用微软官方 x64 .NET 9 SDK，检查安装来源和签名。脚本从系统 Program Files 定位 dotnet.exe，按 [global.json](https://learn.microsoft.com/en-us/dotnet/core/tools/global-json) 选择已装的稳定版 9.0 SDK。本次合成验收使用 9.0.302。

~~~powershell
pwsh -NoProfile -File probes/sts2/build.ps1 -GameCopy 'D:\Test\GameCopy' -Output 'D:\Test\ProbeBuild'
if ($LASTEXITCODE) { throw 'probe build' }
~~~

输出目录须为本地固定盘上全新目录，其父目录已存在且受信任。保持它位于副本与源码目录之外。脚本检查副本版本、两个受管引用的程序集名称、路径和输出，引用源只读。项目只编译 Measure.cs，清空 NuGet 包源、回退源和审核源，独立设置 SDK 工作目录与缓存，关闭自动遥测和后台构建服务器。游戏引用禁止复制到输出。仅将生成的 LanternProbe 文件夹放入测试副本。private-build 包含本地构建信息，探针产物只供本地使用，避免对外分发游戏程序集、日志、存档和个人路径。详见[探针说明](../probes/README.md)。

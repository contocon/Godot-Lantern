# Godot Lantern · 提灯

面向 Godot 4 的 Windows 离线资源分析工具。对照静态引用和实际试玩记录，查找需要复核的资源。提灯没有删除资源的功能。[English](README.md)

## [下载 v0.5.0 Beta](https://github.com/contocon/Godot-Lantern/releases/tag/v0.5.0-beta-mitnc)

在发布页的 **Assets** 中选择一项。两版均包含 Python，适用于 Windows 10/11 x64，需要系统 VC++ v14 x64 运行库。静态扫描工程和独立 PCK v2/v3 无需安装 Godot。

| 版本 | 下载文件 | 用法 |
| --- | --- | --- |
| 安装版 | `Godot-Lantern-0.5.0-beta-mitnc-Setup.exe` | 按向导选择当前用户可写的空目录。 |
| 便携版 | `Godot-Lantern-0.5.0-beta-mitnc-Portable.zip` | 完整解压到新的可写目录，保留 `_internal` 等子目录。 |

本版未签名。请先核对发布来源，用 PowerShell 的 `Get-FileHash -Algorithm SHA256 -LiteralPath 文件名` 将所选文件的摘要与同一发布页的 `SHA256SUMS.txt` 对照。校验不一致时请勿运行。

**首次启动**　打开 `Godot-Lantern.exe`，阅读 [Windows 附加条款](packaging/windows/WINDOWS-TERMS.txt)，勾选同意后点「同意并继续」。安装版与便携版共用当前用户对同一份条款的确认。若无法保存，本次确认仅在此次运行有效。[第三方声明及 LGPLv3 源码](THIRD_PARTY.md) · [重组说明](RELINK.md)

**升级与复测**　先退出旧版并备份 `data`。安装版选回原目录。从 0.4.2 升级时，安装器核对旧版专用探针，安装成功后清理核验通过的原件。若提示另选空目录，请保留原安装目录，另行安装。便携版请完整解压到新目录。换目录后按需复制备份的 `data`。重扫工程，再试玩提示复测的场景。

**卸载与恢复**　运行安装目录里的 `unins000.exe` 可卸载，保留 `data`。原目录若只剩 `data` 且含有效的 `lantern.db`，可选回原目录重装。若还有其他文件，请保留原目录并另选空目录安装。

**本地数据打不开时**　先备份整个数据目录。可在启动提示中选独立空目录继续，默认是原目录旁的 data-recovery。原记录保留在原处。下次在提示中选回同一目录，或在启动前用 LANTERN_HOME 指向它。

[![MITNC-1.0 · No Claude](https://img.shields.io/badge/MITNC--1.0-No%20Claude-b52b32.svg)](LICENSE)

![演示工程概览](docs/overview.png)

## 从源码启动

如需本地构建，请使用与目标版本对应的源码，按下方「开发与构建」操作。

## 试玩并分析

[接入指南](docs/enhanced.md) · [探针源码](probes/README.md)。拖入工程，点「试玩并分析」。提灯在临时副本自动挂载探针并导入资源。退出后查看本次新增确认，点「查看待检查」复核剩余文件。

## 第一次使用

1. 打开提灯，默认显示中文。可在左侧切换 English。
2. 点「打开示例 · Beacon」即可扫描随包工程，查看资源、引用和重复文件。也可拖入自己的工程目录、project.godot 或 .pck。每次扫描自动保存快照。设置中每行一个排除规则，例如 addons 或 *.bak。
3. 概览和 HTML 报告用「—」表示暂无记录、未勾选记录或仅选中历史记录。已观察占比按所选记录中当前版本确认加载的文件数计算。在「资源浏览」筛选状态、按列排序、双击查看证据。右键复制路径、定位目录或查看引用。引用树可展开间接引用。修改测试副本并重新扫描后，在「快照对比」选择任意两次记录。
4. 自动试玩需要与工程匹配的 Godot 4 编辑器，随附探针面向 Godot 4.5 及以上版本。编辑资源后请先重新扫描。试玩准备时发现已扫描素材变动，会提示重扫并停止本次启动。首次按提示选择引擎并确认，测试名可留空。如果引擎已移动，在「设置」点「浏览」重选 Godot 4 程序，保存后再点「试玩并分析」。只对可信内容执行试玩。
5. 报告建议导出到工程外。HTML 可离线阅读，CSV 适合筛选，JSON 保留完整结构。默认隐藏工程名与测试名，设置中可切换。分享前请核对资源相对路径。

## 分析发行包

拖入独立 Godot 4 PCK v2/v3，查看包内体积、重复组、依赖和外置库。暂不支持 PCK v4、嵌入 EXE 的包、加密目录和稀疏包。点「运行追踪」可直接导入日志。要启动可信副本，请先重新扫描，再选择 PCK 旁的同名 EXE 并确认。增强采样需要在开发副本导出前接入 GDScript 探针。启动游戏可能写入存档或触发同步。详见[发行包指南](docs/packages.md)。

## 怎样解读

- **潜在动态引用**列出脚本用常量字符串数组可以拼出的资源路径。双击查看脚本和行号，再试玩对应场景。加载统计只采用运行证据。
- **历史曾加载**表示旧记录中曾加载这个路径。修改脚本、场景或素材后请重扫并复测。原样重扫会沿用匹配的确认记录。
- 静态引用来自文本匹配和 UID 映射。可达性从主场景及自动加载项计算。二进制场景、资源和模型等标注解析限制。文件损坏、全局类同名、脚本拼接、外部配置都可能造成漏报或误报。
- 已确认加载汇总完成事件、退出驻留与缓存命中。单次失败优先，后续重试成功单独计入。动态加载表示观察到加载但没有找到明确静态引用。缓存、预加载、直接文件读取、内存生成和未游玩的分支都会影响结果。导入日志显示导入时刻。文件变动后请重新扫描。提灯核对整个扫描范围的相对路径和内容哈希，旧版缺少哈希的记录保留在本地，排除在当前确认数之外。导入日志按所选快照保存，请选择对应版本的日志。
- **待检查**的文件可先核对动态路径、测试脚本和关卡分支。重复文件请逐一检查各自的引用来源。体积按扫描范围内的源文件统计，不单计 .uid 和 .import 侧车。单列 .godot/imported 缓存，未测量导出包。
- 使用文件大小、时间及侧车信息复用扫描结果。保留时间戳的同大小改写可能漏检。实测环境包括 Windows 11 x64、Godot 4.7 和 4.5.1。其他引擎版本的日志格式和 Windows 10 兼容性仍需测试。

## 隐私与存储

应用无登录、上传、遥测或商业接口。静态扫描不执行游戏。启动游戏将以当前用户权限运行外部程序，游戏可以联网或写入缓存、存档等。仅运行你信任的副本。提灯按清单向子进程传递必要环境变量。Windows 下请直接选择游戏程序，启动器先退出时，其余子进程会在短暂等待后关闭。便携目录 data/lantern.db 保存设置、工程绝对路径、快照和归一化运行记录。可通过 LANTERN_HOME 更换位置。请勿公开数据目录。普通采集日志为临时文件。增强采集在 data/traces 保存日志和采样，在 data/profiles 保存独立测试环境。

## 开发与构建

Windows x64、PowerShell 7、CPython 3.13。请从可信源码根目录运行，首次准备依赖需要联网。已有完整 wheel 目录时，第一行可加 --wheelhouse .release-tools/wheels。开发版写入 dist，保留旧目录。使用可编辑安装的开发者可继续用 python -m pip install -e ".[dev]"，只在独立开发环境中使用。

~~~powershell
py -3.13 -I scripts/locked_env.py --dest .venv
if ($LASTEXITCODE) { throw 'Dependency check failed' }
$env:PYTHONPATH = "$pwd\src"
.\.venv\Scripts\python.exe -m lantern.main
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -I -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }
pwsh -NoProfile -File scripts/build.ps1 -SkipInstall
~~~

### 开发环境安装失败怎么办

- `Destination already exists`：锁定环境工具不会覆盖已有目录，首次安装失败后也是如此。保留原目录，改用尚不存在的新目录；启动、测试和构建都使用这套新环境。
- `Remove pip source/target overrides`：当前进程设置了 `PIP_INDEX_URL`、`PIP_EXTRA_INDEX_URL`、`PIP_FIND_LINKS` 或其他 pip 来源／安装目标覆盖变量。用 `Get-ChildItem Env:PIP_* | Select-Object -ExpandProperty Name` 只查看变量名，不要把变量值发到 Issue。换到没有这些覆盖变量的干净 PowerShell 会话。若新会话仍继承不需要的覆盖变量，只在当前会话移除对应项（例如 `Remove-Item Env:PIP_INDEX_URL`），保留系统级设置。不要关闭哈希校验。
- `Missing or unexpected wheelhouse entry` 或 `Wheel digest mismatch`：离线安装时，核对文件名与[锁文件](requirements/windows-py313.lock)是否一致，另备目录重新获取经过审核的原版 wheel。
- `Existing dist/Godot-Lantern was preserved`：需要第二份构建产物时，请在新的可信源码目录构建，脚本不会覆盖原来的成品。

例如，首次准备环境失败后，可在仓库根目录的 PowerShell 7 中执行以下命令（如果 .venv-retry 已存在，请改用其他新名字）：

~~~powershell
py -3.13 -I scripts/locked_env.py --dest .venv-retry
if ($LASTEXITCODE) { throw 'Dependency check failed' }
$env:PYTHONPATH = "$pwd\src"
.\.venv-retry\Scripts\python.exe -m lantern.main
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv-retry\Scripts\python.exe -I -m pytest -q
if ($LASTEXITCODE) { throw 'Tests failed' }
pwsh -NoProfile -File scripts/build.ps1 -SkipInstall -PythonHome "$pwd\.venv-retry"
~~~

报告可复现的安装问题时，请附上首条错误、相关 Windows／Python／Godot 版本，以及失败发生在依赖准备、启动、测试还是打包阶段。不要上传凭据、含隐私的原始日志或本地数据库。

### 正式构建与独立验包

先按 [打包说明](PACKAGING.md) 配置审核过的 Inno 和配套 Qt 源码，使用干净 Git 提交。离线构建可在打包命令末尾加 --wheelhouse .release-tools/wheels。验证其他下载时，把发布页的 10 个发行附件按原名放在同一个空目录中，将 `$dir` 指向该目录。GitHub 自动生成的源码快照请另存。使用可信源码中的校验脚本。

~~~powershell
$reviewed = Read-Host 'Full reviewed Git SHA'
py -3.13 -I -S -X utf8 scripts/package_release.py --reviewed $reviewed
if ($LASTEXITCODE) { throw 'Release build failed' }
$dir = (Get-ChildItem releases -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
pwsh -NoProfile -File scripts/verify_release.ps1 -Directory $dir
if ($LASTEXITCODE) { throw 'Verification failed' }
Get-FileHash -LiteralPath "$dir\SHA256SUMS.txt" -Algorithm SHA256
~~~

同源哈希用于发现损坏。通过独立可信渠道确认清单摘要后，可将 -ExpectedListHash 和该值传给校验脚本。

### 人工更新锁

按 [依赖审核](docs/dependencies.md) 另备新目录下载候选 wheel，生成候选锁并逐项审查。

~~~powershell
py -3.13 -I scripts/review_wheels.py .release-tools/wheels | Set-Content -Encoding ascii build/candidate.lock
if ($LASTEXITCODE) { throw 'Wheel review failed' }
git diff --no-index requirements/windows-py313.lock build/candidate.lock
~~~

审查通过后再单独更新锁，重新验证全新环境。参阅[维护清单](docs/maintenance.md)、[报告问题](SECURITY.md)和[贡献指南](CONTRIBUTING.md)。

## 许可

我们选择 [MITNC-1.0](LICENSE)，拒绝授权 Anthropic 使用提灯进行模型训练、评估及第 2 条所列的其他活动。独立开发者为自己的项目工作时，可以自行选择工具。再分发提灯时，请保留完整许可证及其中的限制条款。

## 赞助

赞助入口预留，尚未开放。

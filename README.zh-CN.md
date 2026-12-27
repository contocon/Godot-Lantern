# Godot Lantern · 提灯

**Windows 安装版**　运行 Setup.exe，选择当前用户可写的空目录。升级请先退出提灯并选择原安装目录。运行安装目录内的 unins000.exe 可卸载。默认保留 data 中的记录。卸载后，原目录若只剩 data 且含有效的 lantern.db，可选回原目录重装。若还有其他文件，请保留原目录并另选空目录安装。便携版直接解压使用。

**本地数据打不开时**　先备份整个数据目录。可在启动提示中选独立空目录继续，默认是原目录旁的 data-recovery。原记录保留在原处。下次在提示中选回同一目录，或在启动前用 LANTERN_HOME 指向它。

Windows 10/11 x64 · 使用系统 VC++ v14 运行库。请先阅读并同意 [Windows 附加条款](packaging/windows/WINDOWS-TERMS.txt)。[第三方声明及 LGPLv3 源码](THIRD_PARTY.md) · [重组说明](RELINK.md)

面向 Godot 4 的 Windows 离线资源分析工具。当前版本 v0.4.1。[English](README.md)

[![MITNC-1.0 · No Claude](https://img.shields.io/badge/MITNC--1.0-No%20Claude-b52b32.svg)](LICENSE)

![演示工程概览](docs/overview.png)

## 从源码启动

仓库提供源码。按下方「开发与构建」安装依赖并启动，或在本地构建便携版。可选的《杀戮尖塔 2》适配器面向 Windows v0.113.0，使用 .NET 9 SDK 和你自己的游戏副本在本地编译。首次在独立测试档中启用 LanternProbe，然后退出并重新试玩。

## 试玩并分析

[接入指南](docs/enhanced.md) · [探针源码](probes/README.md)。拖入工程，点「试玩并分析」。提灯在临时副本自动挂载探针并导入资源。退出后查看本次新增确认，点「查看待检查」复核剩余文件。

## 第一次使用

1. 把便携包完整解压到可写目录，双击 Godot-Lantern.exe。保留旁边的 _internal 目录。静态分析不需要安装 Godot。
2. 点「打开示例 · Beacon」即可扫描随包工程，查看资源、引用和重复文件。也可拖入自己的工程目录、project.godot 或 .pck。每次扫描自动保存快照。设置中每行一个排除规则，例如 addons 或 *.bak。
3. 概览和 HTML 报告用「—」表示暂无运行记录或未勾选记录。选中记录后，已观察占比按确认加载的文件数计算。在「资源浏览」筛选状态、按列排序、双击查看证据。右键复制路径、定位目录或查看引用。引用树可展开间接引用。修改测试副本并重新扫描后，在「快照对比」选择任意两次记录。
4. 自动试玩需要匹配的 Godot 编辑器。编辑资源后请先重新扫描。试玩准备时发现已扫描素材变动，会提示重扫并停止本次启动。首次按提示选择引擎并确认，测试名可留空。如果引擎已移动，在「设置」点「浏览」重选 Godot 4 程序，保存后再点「试玩并分析」。适配的《杀戮尖塔 2》v0.113.0 需要 .NET 9 SDK，在可信测试副本上本地编译模组，首次在游戏的独立测试档里启用 LanternProbe。其他发行包可在运行追踪页导入日志。只对可信内容执行试玩。
5. 报告建议导出到工程外。HTML 可离线阅读，CSV 适合筛选，JSON 保留完整结构。默认隐藏工程名与测试名，设置中可切换。分享前请核对资源相对路径。

## 分析发行包

拖入独立 Godot 4 PCK v2/v3，查看包内体积、重复组、依赖和外置库。追踪时使用可信副本，选择与包同名、同目录的游戏 EXE，或直接导入运行日志。启动游戏可能写入存档或触发同步。详见[发行包指南](docs/packages.md)。

## 怎样解读

- 静态引用来自文本匹配和 UID 映射。可达性从主场景及自动加载项计算。二进制场景、资源和模型等标注解析限制。文件损坏、全局类同名、脚本拼接、外部配置都可能造成漏报或误报。
- 已确认加载汇总完成事件、退出驻留与缓存命中。单次失败优先，后续重试成功单独计入。动态加载表示观察到加载但没有找到明确静态引用。缓存、预加载、直接文件读取、内存生成和未游玩的分支都会影响结果。导入日志显示导入时刻。文件变动后请重新扫描。提灯按相对路径和内容哈希匹配历史，旧版缺少哈希的记录保留在本地，排除在当前确认数之外。导入日志按所选快照保存，请选择对应版本的日志。
- **待检查**的文件可先核对动态路径、测试脚本和关卡分支。重复文件请逐一检查各自的引用来源。体积按扫描范围内的源文件统计，不单计 .uid 和 .import 侧车。单列 .godot/imported 缓存，未测量导出包。
- 使用文件大小、时间及侧车信息复用扫描结果。保留时间戳的同大小改写可能漏检。实测环境包括 Windows 11 x64、Godot 4.7 和定制 4.5.1 发行版。其他引擎版本的日志格式和 Windows 10 兼容性仍需测试。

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

### 正式构建与独立验包

先按 [打包说明](PACKAGING.md) 配置审核过的 Inno 和配套 Qt 源码，使用干净 Git 提交。离线构建可在打包命令末尾加 --wheelhouse .release-tools/wheels。验证其他下载时，将 $dir 设为该完整目录并使用可信来源的校验脚本。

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

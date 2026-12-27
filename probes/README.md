# Godot Lantern 0.4.2 Beta · 缓存探针

优先使用顶部「试玩并分析」。以下步骤供手动接入时参考，接入后在「运行追踪」勾选「自备探针」。保留独立测试存档，游戏仍可能使用平台账户、云同步或自己的保存目录。

## Godot 4.5+ 工程

1. 将 [lantern_probe.gd](lantern_probe.gd) 复制到工程副本根目录。
2. 在 Godot 项目设置 → 全局 → 自动加载中添加此文件，命名为 LanternProbe。保存工程并重新扫描。
3. 运行时由提灯传入会话目录。测试结束后可在项目设置移除该自动加载项。探针脚本本身也会出现在工程资源中。

## Slay the Spire 2 · Windows x64

适配 v0.113.0 的 .NET 9 模组接口。准备 .NET 9 SDK、对应目标包及含 data_sts2_windows_x86_64 的游戏副本。从本目录在 PowerShell 运行，按本机位置替换两个目录。输出路径应是尚未创建的新目录。

```powershell
.\sts2\build.ps1 -GameCopy 'D:\Test\GameCopy' -Output 'D:\Test\ProbeBuild'
```

构建脚本使用本地 sts2.dll 与 GodotSharp.dll 编译，NuGet 源列表为空。将输出中的 LanternProbe 文件夹（仅 DLL 和 JSON）放入副本的 mods 目录，检查目录结构为 mods/LanternProbe/LanternProbe.dll 和同名 JSON。在隔离测试档中按游戏提示启用模组，重启后追踪。移出这一个模组目录即可撤回。其他游戏版本请按其公开模组接口重新核对兼容性。

## 采样和诊断

环境变量 LANTERN_TRACE_DIR 指向每次运行单独创建的绝对目录。paths.txt 和 priority.txt 为 UTF-8，每行一个 res:// 路径，优先队列可留空。探针每帧最多检查 64 个优先路径与 128 个全量路径，仅查询 ResourceLoader.has_cached。首次命中按原始路径去重，首次发现时间受轮询间隔影响。短时资源、绕过缓存的请求和独立文件读取可能漏采。

输出 cache.tsv 采用 UTF-8 制表符分隔。首次命中行依次为帧号、res:// 路径。每帧结束行依次为帧号、#、查询微秒数、全量队列下次索引（0 表示本轮完成）。帧号从探针开始运行时计数，查询耗时统计截止于写盘前。输出文件已存在、环境变量缺失或队列为空时探针保持静默。遇到缺少采样时，检查自动加载、模组启用状态、文件权限和游戏日志。

## English

Use a trusted development copy and separate test saves. For a Godot 4.5+ project, copy lantern_probe.gd into the project and register it as LanternProbe under Project Settings → Globals → Autoload. For Slay the Spire 2 v0.113.0 on Windows x64, run the PowerShell command above with a local .NET 9 SDK and a fresh output directory. Place only the generated LanternProbe folder inside the copy's mods directory and enable the mod in the test profile. Rescan the copy and start enhanced tracing from Lantern. Remove the Autoload entry or move the mod folder out of the copy to detach it.

The probe reads paths.txt and optional priority.txt from LANTERN_TRACE_DIR, checks up to 128 regular and 64 priority entries per frame and writes first hits and sampling times to a new cache.tsv. Cache observations include preloads. Fast releases and direct reads may escape sampling.

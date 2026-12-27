# 增强运行时追踪 · v0.4.2 Beta

## 从旧版升级

退出旧版并备份数据。升级后重新扫描，尤其是子目录里使用相对路径的脚本。`load()` 和 `ResourceLoader.load()` 按工程根目录解析，`preload()` 按脚本所在目录解析。

若以前在扫描后改过素材，旧记录可能对应其他版本。保留历史，重新试玩相关场景，在「运行追踪」中只勾选新记录再导出。新版本会在自动试玩前检查副本，发现素材变化就停止并提示重扫。

## v0.4.1 升级提示

- 试玩、导入和本地编译仅继承必要的系统和运行环境变量。Windows 通过独立作业管理本次进程树，主进程正常退出后给辅助进程 2 秒收尾。若强制结束残留进程，记录标为中断。请直接选择主程序。
- 游戏副本的本地 SAVE 在正常退出后整目录切换，保留上一份到 local-save.previous。独立用户目录仍按工程持续保存。程序仍有当前用户的文件和网络权限。
- 文件变动后重新扫描。历史按路径及内容指纹比较，版本不明的旧数据只保存在原始记录中。导入时请选择与当前快照一致的日志。过滤过的记录用“—”显示新增数。
- 桌面导出默认隐藏工程名、测试名和采样目录。内嵌路径、常见凭据及邮箱会尝试脱敏。请自行复核相对资源路径和自定义文本。
- 单文件引用上限为 65,536 项、4 MiB 文本，单次扫描上限为 500,000 项、64 MiB。超限时缩小范围再扫描，读取期间文件发生变化时等待导入结束后重扫。

## 推荐用法

1. 把工程文件夹或 project.godot 拖入提灯。扫描完成后点「试玩并分析」。首次选择匹配版本的 Godot 编辑器，确认要运行的路径。测试名称默认采用当前时间。
2. 提灯创建临时副本，注册自动加载脚本，预导入资源，再启动副本。试玩你关心的分支后正常退出。首次确认数量按路径与该工程全部历史比较。多次试玩可在运行页勾选需要合并的记录。
3. 点「查看待检查」按大小复核，双击查看理由。优先试玩尚未进入的场景，关注测试脚本、导出配置、动态路径和预加载。HTML 报告列出体积最大的 20 个候选项，完整清单在 CSV 与 JSON。

Godot 4.5+ 工程使用随附 GDScript。可在设置中更换引擎。自动试玩忽略 .godot、.import 缓存和常见版本控制、虚拟环境目录，遇到链接停止。请预留副本及导入缓存空间。C# 编译、工程外依赖、固定路径和编辑器插件可能需要单独配置。每次关闭后清理临时副本，独立用户目录和采样保存在提灯数据目录。自动模式仅运行可信工程，隔离目录仍允许程序访问网络及固定路径。

《杀戮尖塔 2》Windows v0.113.0 可直接拖入 SlayTheSpire2.pck。提灯检查 release_info.json、同名程序及运行库，复制运行所需文件，略过原有 mods、SAVE 和 Sentry。通用包附带探针源码。检查本次程序、目标、编译器与权限，确认后使用本地 .NET 9 SDK 和可信测试副本中的程序集离线编译。新测试档需要在游戏中启用一次 LanternProbe，然后退出并重新试玩。建议保留默认片头。游戏本地 SAVE 使用提灯自己的测试记录。其他 PCK 可导入日志。

## 手动模式

1. 选一个可信的完整副本，确认副本保存进度的位置。普通追踪沿用当前用户环境。增强启动给子进程设置独立的 APPDATA、LOCALAPPDATA、USERPROFILE、HOME、临时目录、XDG 及部分 .NET 目录。游戏仍可访问固定路径、平台账号、网络和云存档。
2. 按[探针接入说明](../probes/README.md)准备测试工程。Godot 工程可注册 GDScript 自动加载项。《杀戮尖塔 2》v0.113.0 使用独立 .NET 9 模组，在副本测试档里启用，保留默认片头。其他游戏需要相应的开发版或模组入口。提灯只在自己的数据目录准备采样文件。
3. 打开工程或独立 PCK，扫描后进入「运行追踪」，勾选「自备探针」，点击「增强启动」。检查启动目标和测试名。第一次进入新测试档可能要先启用探针，再次增强启动。每个副本路径复用同一测试环境。
4. 玩到目标场景，等待预加载结束后停留几秒，再正常退出。打开本次记录查看缓存命中、轮次和耗时。筛选「缓存命中」，双击资源看首次命中帧。若没有采样，运行详情会提示检查探针，普通日志仍可查看。
5. 复查已有记录时勾选「自备探针」，依次选择同一次运行的详细日志和 cache.tsv。手动导入依赖用户选择正确配对。取消第二个文件选择会放弃导入。普通追踪可独立使用。

## 结果怎么看

每帧轮询 128 条候选路径和最多 64 条优先路径。优先路径来自最近三次记录中的请求与缓存命中。Godot 通过 [ResourceLoader.has_cached](https://docs.godotengine.org/en/4.5/classes/class_resourceloader.html#class-resourceloader-method-has-cached) 查询缓存，探针按路径记录首次命中。帧号从探针启动时计数。预加载也会命中，轮询之间释放、跳过缓存和直接读取的文件可能漏采。

- 已确认加载合并完成事件、退出驻留和缓存命中。导入别名按实际包条目去重。单次失败优先，后续重试完成和失败历史可以同时保留。
- 请求覆盖率为已有确认依据的请求路径数除以成功映射的 Godot 请求路径数。额外命中的缓存单独计入已确认总数。FMOD 音频包请求和已加载图集单列，图集子路径保留原名。JSON 可查 bank_requests、atlases 和 first_frame。
- 耗时统计包括探针查询与拼接记录，截止到写盘前。长时运行按倍增间隔抽样计算耗时，JSON 的 timing_stride 为间隔。首次命中和覆盖率使用全部完整帧。日志截断时保留连续完整帧。
- 增强启动的原始日志、采样和路径名单保存在 data/traces/run-*，独立测试档保存在 data/profiles。可用 LANTERN_HOME 指定数据目录。原始日志可能含环境变量、账户标识和本机路径，请留在本机。升级建议解压到新目录，关闭旧版后复制需要沿用的 data 子目录。

## 实现选择

2026-12-24 核对 [Godot 提交记录](https://github.com/godotengine/godot/commits/master/) 和 [ModTemplate-StS2 提交记录](https://github.com/Alchyr/ModTemplate-StS2/commits/master/)，所见最新提交均为 2026-12-22。Godot 使用 MIT，直接从脚本调用公开接口即可，改引擎会要求重新构建游戏。模组模板适合 .NET 开发，需要匹配游戏和构建依赖，仓库首页未列明许可。本版自行实现两个轻量探针，分发源码，游戏程序集由开发者在本机引用。

## English

Click **Play & analyze** to automatically stage a temporary project copy, attach a probe, import and run. Select Review after closing the game. The Windows adapter supports Slay the Spire 2 v0.113.0 and may need one in-game mod opt-in. For manual setup, follow [probe setup](../probes/README.md), scan the copy, enable the manual probe checkbox under Runtime and launch. Enable the mod in the separate test profile when needed. Close the game after preloading. Alternatively import a verbose log and its matching TSV. View first observed frames under Cache hits. Coverage counts mapped Godot requests with completion, exit or cache evidence. Preloads count too. Short-lived objects may be missed. Enhanced launches redirect common user directories but games retain regular file and network permissions. Keep traces/ and profiles/ private.

## 运行和导入边界

打开、拖入、扫描、查看历史、导入已有日志及导出保持离线，启动前会显示本次实际程序与目标。按 Enter、关闭确认框或取消均保留静态查看。目标变化需重新确认。副本仍有当前用户权限，可以读写其他文件及联网。只选择可信项目和程序。旧数据库仍按原有 schema 本地读取。

扫描和导入遇到越界路径、重解析点、重复映射或读取超限时，请缩小范围后重试。工程目录和缓存各限 30 万项、64 MiB 路径，单行源文本 1 MiB，源读取与包有效载荷各限 128 GiB。日志 256 MiB、200 万行、单行 1 MiB，TSV 256 MiB、500 万行、单行 128 KiB。历史记录解压上限 512 MiB。导出前检查相对资源名。分享示例可写为「[local]，用户 [email]，验证信息 [secret]，Beacon 命中 8/8」。

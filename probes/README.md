# Godot Lantern 0.5.0 Beta · 缓存探针

Godot 源码工程可使用顶部「试玩并分析」。以下步骤供手动接入时参考，接入后在「运行追踪」勾选「自备探针」。保留独立测试存档，游戏仍可能使用平台账户、云同步或自己的保存目录。

## Godot 4.5+ 工程

1. 将 [lantern_probe.gd](lantern_probe.gd) 复制到工程副本根目录。
2. 在 Godot 项目设置 → 全局 → 自动加载中添加此文件，命名为 LanternProbe。保存工程并重新扫描。
3. 运行时由提灯传入会话目录。测试结束后可在项目设置移除该自动加载项。探针脚本本身也会出现在工程资源中。

测试 PCK 时请在接入后重新导出。Godot 4.5 的短暂资源可在开发副本中使用 `LanternProbe.observe(load(path))`，详见[增强追踪](../docs/enhanced.md)。

## 采样和诊断

环境变量 LANTERN_TRACE_DIR 指向每次运行单独创建的绝对目录。paths.txt 和 priority.txt 为 UTF-8，每行一个 res:// 路径，优先队列可留空。探针每帧最多检查 64 个优先路径与 128 个全量路径，通过 ResourceLoader.has_cached 查询缓存。首次命中按原始路径去重，首次发现时间受轮询间隔影响。短时资源、绕过缓存的请求和独立文件读取可能漏采。

输出 cache.tsv 采用 UTF-8 制表符分隔。首次命中行依次为帧号、res:// 路径。每帧结束行依次为帧号、#、查询微秒数、全量队列下次索引（0 表示本轮完成）。帧号从探针开始运行时计数，查询耗时统计截止于写盘前。输出文件已存在、环境变量缺失或队列为空时探针保持静默。遇到缺少采样时，检查自动加载、文件权限和游戏日志。

4.5 系列还会记录同步加载成功返回的路径和当前场景路径，行内依次为帧号、+ 和 res:// 路径。退出前最后一批记录可用帧号和 end 提交。解析时要有同局匹配请求和完整的结束行。缓存首帧只取实际轮询结果。

## English

Use a trusted development copy and separate test saves. For a Godot 4.5+ project, copy lantern_probe.gd into the project and register it as LanternProbe under Project Settings → Globals → Autoload. For an export, attach the probe in your development copy before building the PCK. Rescan the result and use **Runtime** to launch the trusted copy with **Own probe** selected. To detach the probe, remove any explicit observation calls and the Autoload entry from the development copy.

The probe reads paths.txt and optional priority.txt from LANTERN_TRACE_DIR, checks up to 128 regular and 64 priority entries per frame and writes first hits and sampling times to a new cache.tsv. Cache observations include preloads. Fast releases and direct reads may escape sampling. On 4.5, the + rows record successful load returns or scene paths. The end marker commits pending results at shutdown without adding a cache polling frame. See [enhanced tracing](../docs/enhanced.md).

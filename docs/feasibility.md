# Godot 运行追踪技术验证 · v0.1.0

2026-12-24，在 Windows 上使用 Godot 4.7.stable.official.5b4e0cb0f 控制台版验证。演示工程的配置版本为 4.4。

**结论**　详细日志能补充静态分析漏掉的动态路径，适合多次测试后取并集。例如，脚本连续加载两次纹理，日志只记了一次。核对渲染或播放效果时请在游戏内检查。合并时选用同一版本的可信日志。

## 复现实验

将 [Beacon](../examples/beacon) 复制到可写测试目录，先在 Godot 编辑器中导入一次，或按以下命令操作。使用 PowerShell 7、Python 3.11+，工作目录为仓库根。把两个变量替换为实际位置。只对可信副本执行引擎命令，导入也可能执行编辑器扩展。

```powershell
$engine = 'D:\Tools\Godot_v4.7-stable_win64_console.exe'
$copy = 'D:\Tests\beacon'
Copy-Item examples\beacon $copy -Recurse
& $engine --headless --path $copy --import
& $engine --headless --path $copy --verbose *> default.log
& $engine --headless --path $copy --verbose -- --extra *> extra.log
python examples/verify.py default.log
python examples/verify.py extra.log --extra
```

上面的复制命令假定目标目录尚不存在。首次导入创建 .godot 缓存和 UID 索引。请将导入日志和游戏日志分开。无头运行会自动结束，有窗口时关闭示例窗口即可结束采集。[机器可读预期](../examples/expected.json) 存放在示例工程外，避免测试清单本身引入引用。核验脚本针对 4.7 的具体格式，已在两份实际日志上分别返回 8 和 9 个不同源文件。

| 测试对象 | 静态证据 | 4.7 实测 |
|---|---|---|
| main.tscn、main.gd、theme.tres | 工程入口与场景外部引用 | 三者都有完成行 |
| 灯 标 +01.svg | 由变量拼接路径，包含中文、空格和加号 | 连续两次 load 返回同一对象，has_cached 为 true，仅一组源文件加载行 |
| settings.cfg 与 silent.wav | 配置记录完整音频路径 | ConfigFile 读取配置本身无资源加载行，随后加载静音 WAV 有记录 |
| hidden.tres | 常量 preload | 加载完成，未在界面展示 |
| optional.tres | 可选分支明确引用 | 默认不出现，传入 --extra 时出现 |
| orphan.tres | 无已知引用 | 两次都未出现 |
| copy.tres | 和 hidden.tres 内容完全相同 | 仅 hidden.tres 出现在日志中 |
| identity.tres | 通过 uid://bu22a0j2h00kd 查找 | ResourceUID 解析和日志均返回源路径 |
| light.gdshader | 直接加载 | 有记录，未验证 GPU 编译或渲染 |
| project.godot | 引擎启动配置 | 无对应资源加载行 |

## 日志样本与反例

以下为实测摘录。UTF-8 路径需要保留空格。源文件与内部导入产物有各自的记录。

```text
Loading resource: res://灯 标 +01.svg remapped: res://灯 标 +01.svg
Loading resource: res://.godot/imported/灯 标 +01.svg-4052ae7f78e36364d0a6c7e33910b9ba.ctex remapped: res://.godot/imported/灯 标 +01.svg-4052ae7f78e36364d0a6c7e33910b9ba.ctex
Completed load for: 'res://灯 标 +01.svg' remapped 'res://灯 标 +01.svg' at thread -1
PROBE double=true cached=true
PROBE uid=res://identity.tres
PROBE deps=["res://main.gd", "res://theme.tres"]
```

纹理的 .ctex 和音频的 .sample 可通过相邻 .import 的 source_file 和 dest_files 关联到源文件。两种路径合并后按源文件去重。PROBE 行由示例输出，用于交叉核验。环境还报告系统根证书读取失败并加载内置证书，示例在离线条件下仍完成两次验证。

在另一份测试副本中主动加载缺失路径，返回 null，日志却仍有完成行。

```text
Loading resource: res://not-found.tres remapped: res://not-found.tres
ERROR: Cannot open file 'res://not-found.tres'.
Failed loading resource: res://not-found.tres
Completed load for: 'res://not-found.tres' remapped 'res://not-found.tres' at thread -1
```

因此解析器需要关联失败记录。日志被裁剪、格式变化、同一路径失败后重试以及线程交错都可能留下歧义。另一个真实工程中，主场景加载后有 13 份脚本能通过缓存查询命中，只有其中 1 份脚本有加载完成行。即使详细日志没有报错，也可能漏掉脚本依赖。

## 引擎辅助方案

- 在测试副本使用 [ResourceLoader.get_dependencies](https://docs.godotengine.org/en/4.7/classes/class_resourceloader.html#class-resourceloader-method-get-dependencies) 检查示例文本场景，得到 main.gd 和 theme.tres。用 ResourceSaver 将同一场景写成 binary.scn 后再查，得到同样两条路径，顺序不同。另一个包含多条 preload 的 .gd 查询返回空数组。这个 API 适合补查二进制场景。当前版本通过文本匹配提取脚本依赖。
- [ResourceUID](https://docs.godotengine.org/en/4.7/classes/class_resourceuid.html) 的 text_to_id 与 get_id_path 已在示例中校验。离线索引可能缺少 sidecar 或遇到 UID 冲突，此时提灯会标注解析受限。
- 可在受信任的测试副本上用临时 SceneTree 脚本或 Autoload 遍历候选路径并查询 [has_cached](https://docs.godotengine.org/en/4.7/classes/class_resourceloader.html#class-resourceloader-method-has-cached)。本实验验证了前者。轮询可能漏掉短生命周期资源，查询成本随候选数增长，也无法区分编辑器预热、首次访问或重复使用。当前版本不向工程注入插件。
- [Godot 命令行文档](https://docs.godotengine.org/en/4.7/tutorials/editor/command_line_tutorial.html) 将 --verbose 定义为详细输出开关，没有保证稳定的资源事件格式。其他引擎构建、导出包、原生扩展、C#、FileAccess、内存生成资源与被跳过的分支需要另行验证。

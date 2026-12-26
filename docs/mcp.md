# Maya MCP 与命令行

Node.js 20 以上可直接运行，无需安装运行时依赖。DSH 和 MCP 使用相同的工具定义。每个服务进程有独立的 Maya 会话，跨进程不共享场景。

## 接入 Codex

将下面的路径换成本机仓库和 mayapy 的绝对路径。使用 Node 直接启动，避免 npm 提示混入 stdio。

```toml
[mcp_servers.maya]
command = "node"
args = ["D:/tools/dsh-plugin-maya/scripts/maya-mcp.mjs"]
tool_timeout_sec = 200

[mcp_servers.maya.env]
DSH_MAYA_MAYAPY = "D:/tools/Maya2025/bin/mayapy.exe"
MAYA_REPORT_LIMIT = "4000"
```

服务仅使用标准输入输出，支持 initialize、ping、tools/list 和 tools/call。每行一个 JSON-RPC 消息，按到达顺序执行。仅连接受信任的客户端。maya_cmd、maya_session 和 maya_standalone 可以按当前用户权限执行任意 Python。GUI 模式仅适用于同机共享插件路径的 Maya，请使用受信任的本地端口。

## 推荐工作流

1. 通过 maya_session 运行 Python 打开工作副本。默认启动隔离的 mayapy。对陌生文件可使用 executeScriptNodes=False，此时场景脚本中的播放范围也可能未加载。
2. 调用 maya_scene_summary 获取根组、节点数量、渲染相机和当前播放范围。maya_inspect 接收 {"node":"|rig|body"}，列出网格规模、变形器、着色组与输入连接。
3. 修改前调用 maya_snapshot。它通过 exportAll 在临时目录写出同格式 .ma 或 .mb 文件，保留引用和当前文件名。外部依赖仍需保留。需要回退时先保护未保存的修改，再用 Maya 打开返回的路径。
4. 向 maya_check_loop 和 maya_animation_summary 传入例如 {"channels":["cam_storm.tx","cam_storm.rz"],"start":101,"end":461}。最多 16 个标量通道，跨度最多 10000 帧。分析器逐整数帧采样，返回极值、最大单帧步长和关键帧数量。循环检测按 0.01 帧的单侧差分估算首尾速度，closed 表示值吻合，smooth 表示速度吻合。两者共用 tolerance，默认 0.001，速度单位为属性单位每帧。旋转按原始数值比较，不折算整圈。需要另外检查最终变形和视觉效果。
5. 上述五个工具可以加 {"target":"gui"} 操作已打开命令端口的本机 Maya。默认 target 为 session。maya_preview 和 maya_playblast 只操作 GUI。先在 GUI 中打开要看的场景，聚焦视口或指定 panel。示例 {"camera":"cam_storm","panel":"modelPanel4","frame":150,"width":960}。序列改用 start 和 end 替换 frame，包含两端，最多 1000 帧。输出为临时目录中的 PNG 或 PNG 序列。工具会尝试恢复视口相机和当前时间。预览不自动读取后台会话。
6. 退出前保存工作，maya_session 的 stop 或关闭服务将结束后台会话。长调用超时可能终止会话。

## 控制上下文

MCP 仅返回文本报告，默认上限 4000 字符。超长报告会标注截断，此时请缩小查询范围。成功的 maya_session 默认隐藏原生插件日志，传 verbose=true 可查看。大数组建议写入文件，只打印文件路径或统计摘要。截图和快照也只返回路径，请自行清理不需要的临时文件。

## 一次性 CLI

```sh
node scripts/maya-mcp.mjs maya_status '{"probe":false}'
node scripts/maya-mcp.mjs maya_doc_search '{"query":"blendShape","limit":3}'
```

单次命令结束就关闭会话。需要连续编辑时，请使用常驻 MCP 进程。

## 多角色绑定与关键帧检查

在目标 GUI 或常驻会话里打开场景，先调用 `maya_rig_scan`。默认读取 session，GUI 传 `"target":"gui"`。以下各行分别是单次调用的参数。请把示例组名替换成第一步返回的 id。

```json
{}
{"group":"|actor:rig@actor","op":"find","name":"arm"}
{"group":"|actor:rig@actor","op":"detail","name":"arm_CTRL"}
{"group":"|actor:rig@actor","op":"audit","save":true}
```

- 默认按 DAG 根和命名空间分组。角色、道具和摄像机都可能入选。无命名空间的多个角色可传 `roots` 指定各自的绝对 DAG 路径，也可用 `sets` 限制控制器集合。两者都接收字符串数组，后续请求须保留相同范围。单组可省略 group。
- list 和 find 每页 8 条，start 从 0 开始。detail 需要唯一名称，重名时用完整路径。候选来自集合、曲线、名称和已有键，可能包含辅助节点或遗漏自定义控制器。hint 仅为名称推断。layout 标记相对路径与属性布局，无法保证驱动行为相同。
- audit 统计带键通道，offGrid 表示时间表偏离最常见时间表的通道数。unkeyed 为完全无键的候选数。适用于直接时间键，无法证明全属性打键、未烘焙或无表达式。save 会把完整候选清单和本次摘要写入临时 JSON。

### 独立进程试控

`maya_rig_probe` 读取已保存、可信的 .ma 或 .mb 文件。推荐使用未打键的绑定源文件。仅使用独立 mayapy，禁用场景脚本节点，不保存 Maya 文件。未保存修改不会被读取。参数示例为

```json
{"scene":"D:/shots/actor.mb","plugs":["arm_CTRL.rotateZ","spine_CTRL.translateX"],"frame":1}
```

默认在第 1 帧试控。可用相同的 group、roots、sets 限定范围。省略 plugs 时自动为有集合依据或形状和名称同时匹配的节点各选一个轴。limit 默认 6，上限 32。指定 plugs 时使用完整属性名。可通过 markers 指定观测的骨骼或控制器，默认观测组内骨骼。仅在命名空间下有一个候选组且未手动限定范围时，才将同命名空间的其他根骨骼纳入观测。

试控会跳过锁定、有输入或受限的轴，只尝试平移或旋转。每次改动后复原并检查世界矩阵。sample 最多显示六条记录，每条依次为通道、状态、变化的观测点数量和两个代表性节点。辅助骨骼也计入统计。无观测变化可能与 IK/FK 状态或观测点选择有关。最终变形需另行确认。

同一服务进程最多缓存 32 份试控结果。重复请求校验场景、引用的内容哈希和报告是否存在。插件、外部缓存或其他依赖变化时传 `refresh:true`。完整观测保存在 reportPath，含项目路径与节点名，请自行按项目管理和清理。主进程重启后不再使用旧缓存。

本地可运行 `mayapy test/rigs.py` 检查重名节点、命名空间、试控恢复和已打键通道保护。

<a id="sequence-audit"></a>
## 序列贴图检查与低开销交付

在同一个常驻 MCP 服务中打开镜头后，调用 `maya_sequence_audit`。以下是工具参数。默认读取后台 session。检查未保存的 GUI 场景时加 `"target":"gui"` 并先确认端口连接的是目标 Maya。

```json
{"start":101,"end":460,"cycle":[1,180]}
```

上例检查 360 个场景帧。如果从第 1 张开始，区间内有一次 180 → 1 的回绕。工具不移动播放头，不改节点。逐整数帧读取 `frameExtension + frameOffset`。输入范围包含两端，共 2–10000 帧。省略 nodes 时扫描已启用 Use Image Sequence 的 file 节点，超过 8 个请按节点名分批。显式指定的未启用节点显示 disabled。

- 按预期图号给出 cycle 的首尾值。未给出时，所有非 +1 的变化都需复核。不同周期或偏移范围的节点请分开检查。工具不从视口硬件缓存设置推断循环。
- `first`、`last` 为使用偏移后的首尾图号。`wraps` 为正常回绕数，`holds` 为重复次数，`jumps` 为其余非连续变化次数，`outside` 为超出 cycle 的帧数。每节点最多列 3 个样例，格式为 `[目标场景帧,前一图号,当前图号]`。
- `empty` 表示未发现启用的序列。`review` 表示需要复核，比如 `[110,9,11]` 可能是接镜补偿。先核对意图，不能据此自动改键。
- 需要查缺图时再传 `checkFiles:true`。只检查固定绝对路径下、扩展名前有数字的文件名，按样本文件名的位数补零。只检查本次实际引用的图号。驱动路径、相对路径、负数、模板标记、无权限目录等需要另查。存在性检查不能证明图像可解码、内容在动或视口实际加载了它。
- 需要完整取值时传 `save:true`。报告保存在执行 Maya 的机器上，返回 `reportPath`。默认不落盘。长名称或低报告上限可能截断 MCP 文本，请缩小 nodes 范围。

```json
{"nodes":["petalsFile"],"start":101,"end":280,"cycle":[1,180],"checkFiles":true,"save":true}
```

**遇到“像掉帧”时**，先核对实际材质与贴图节点，再看图号和文件。仍有疑问就锁定相机、隔离目标、取异常前后几帧，对照原图的变化。排除镜头运动、形变和编码造成的假象。新路径、位数或序列长度有变化时，先试拍开头、回绕前后与尾帧，确认没有灰片再跑全镜。

### 交接与迭代

1. 先读一条镜头状态，记录场景、相机控制器、交付帧段、循环校验帧、锁定对象、源引用、最新单镜和串片所用版本。用 `maya_scene_summary` 和定向查询复核。未确认的值保持未知。
2. 明确改动范围。试改先做局部对比。要求直接交付时按要求完成。只换颜色贴图且几何不受驱动时可复用 ABC。只拍单镜就更新单镜，记录串片仍使用的版本。
3. 交付前对照应交清单检查启用项、实际时间范围和输出路径。复用未变项应记录来源。只在独立暂存结果通过后覆盖指定版本。
4. 常规回复只回改动、验证范围、例外和结果路径。长日志、全量曲线、逐帧列表留在本地，遇到异常再取附近几帧。完整执行清单见 [Codex 制作规范](../.agents/skills/maya-production/SKILL.md)。

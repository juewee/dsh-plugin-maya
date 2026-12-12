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

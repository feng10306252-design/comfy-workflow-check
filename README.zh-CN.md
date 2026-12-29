# Comfy Workflow Check · 工作流预检

[English](README.md) · MIT · Python 3.10+

在开始耗时的 ComfyUI 视频生成前，先检查导出的工作流 JSON 是否存在断链、残留连接、引用错位和 H3 引导帧越界。它是独立的本地预检工具，不是 ComfyUI 插件，不加载模型、不执行节点、不上传工作流，也不会修改原始 JSON。

## 功能

- 支持常见 ComfyUI 0.4 和 1.x 可视化工作流，包括子图边界、节点和连线表校验。
- 支持 API 格式 JSON；可选导入本机可信的 object_info 节点快照，检查节点是否存在、必要输入和输出端口。
- H3 专项检查：分辨率步长、帧网格、引导帧索引、图像/视频/音频标签、视频配套音频与独立音频的编号。
- H3 24fps 时长计算器；同时显示首帧、中间帧、尾帧的零基索引。10 秒对应 243 帧，索引 0 / 121 / 242。
- 中英双语桌面操作入口，批量命令行和 JSON 报告。
- 只读分析，零第三方运行依赖。未知的动态参数会明确标记，不用旧的控件默认值冒充结果。

## 使用

解压项目源码，在 Windows 双击 start_gui.cmd，或在目录打开终端执行：

```powershell
python -m comfy_workflow_check gui
```

选择一个或多个工作流 JSON，点击「开始检查」。如需留档，保存到一个新的 JSON 文件。GUI 禁止覆盖已有文件。

```powershell
python -m comfy_workflow_check check examples/healthy-workflow.json
python -m comfy_workflow_check check examples/h3-broken-api.json
python -m comfy_workflow_check check "你的工作流.json" --json --redact-names
python -m comfy_workflow_check timeline 10
```

可选：从自己可信的 ComfyUI 本地服务保存 /object_info 数据为 JSON 后，使用 --object-info 传入，检测 API 节点是否在当前安装环境。工具本身不会联网。

提示等级：ERROR 表示结构错误，WARNING 表示潜在问题，INFO 表示解释或无法静态判定的项目。被旁路或禁用的节点也可能有结构错误，不代表当前启用的生成分支必然失败。

## 边界

工具不运行自定义节点，不检查模型是否下载，不判断显卡兼容性，也不能判断生成的视频质量、一致性或动作逻辑；需要结合 ComfyUI 后端校验和真实生成结果。H3 检查面向 ComfyUI 的标准本地节点，不宣称支持不同字段、标签或时序的云服务和第三方修改版。内置四个示例都是原创的合成验证样本，不包含私人工作流、模型和媒体。

报告默认不包含原始提示词、资产路径；会显示时长、帧索引等数值和结构位置，可额外隐藏文件名。分享报告前仍需自己检查。

## 测试

```powershell
python -m unittest discover -s tests -v
```

详细的技术说明和上游参考文档见 [英文 README](README.md)。

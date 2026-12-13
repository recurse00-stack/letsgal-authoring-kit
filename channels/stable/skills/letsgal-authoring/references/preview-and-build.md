# 预览、调试与构建

制作或优化后按[预览采集与复验](preview-review.md)看实际过渡、听实际混音。只核已有材料不连接工程。

只审看录屏、截图或声音先按[视听证据](verification.md#截图录屏与声音)定位异常。启动预览、构建及切换工程仍按实际授权处理。

3.5 插图、音频剪辑、同轨换曲、自动槽及动态片段灰度对照见[宿主字段与验收](studio-3-5.md)。

根据任务选择局部预览、完整调试或交付产物，并记录相应结果。

## 预览范围

临时设置先记原值，结束恢复前核工程和值，保留后来修改。先核真实入口和“继承前文／上文”：继承会快进并采用默认路线；持续 BGM、粒子、镜头或角色残留先查前置剧情。

run_from_start 覆盖顺序主片段。高级调度、前处理和片段流程使用完整调试／玩家入口；debug_control.start 后查 warnings 和实际 cursor，目标不在运行列表时可能回到开头。调度器等待选章而 seek／jump 返回 UNSUPPORTED 时，转用实际入口推进。章末按调度核后续。

r6 重排调试工作台并增加独立分支索引；这些界面入口不改变 MCP 定位方式，仍按当前 ID、cursor 和返回状态操作。

<a id="fragment-save-load-checks"></a>
## 片段存读档与镜头核对

涉及片段／分支内部存档时，用实际保存和读取核对落点、变量、后续历史追加，以及子片段结束后返回父片段。镜头效果同时核结构状态和实际画面；快进与跳转定位分别验证其对应路径。

**Studio 3.0.0 r7 的动态调用路径**：本项目独立样本中，通过扩展 `ctx.flow.callFragment()` 进入子片段，在分支内黑白画面处存档，推进至原色后读档，位置与变量恢复，但镜头状态为 `grayscale` 时画面仍可能为彩色。该路径以状态和画面同时符合为通过条件，必要时用 `preview_capture` 核图；有差异则保留输入与返回并报告受影响项。原生 `callFragment` 的同条件对照恢复黑白；是否改用原生调用取决于作品的动态调用需求，不自动替换已有流程。

独立循环轨读档后继续播放和再次停止已有 r7 样本通过；精确轮次和轮内进度按作品需要另行核对。以上运行证据来自 Studio 预览，独立 Player 仍按实际产物验收。

## 选择与交互

从目标片段可等待位置开始，run_until 到菜单，读取 choice.menuShown 和 options[].index，再 choose 并核终点。连续预览按 position.block 的章／片段／块 ID 定位；位置改变或菜单消失则重读再有限重走。预览前核内容里的扩展、存档或外链副作用。

输入失败记录未验交互。动画看[连续播放](performance.md#连续播放验证)，模态返回看 [UI](ui-and-data.md#状态动作与智能组件)。

## 预览窗口

用 preview_control 执行预览，以 preview_get_state 的实际位置和对白核对推进，需要画面时再用 preview_capture。窗口失焦或被其他窗口遮挡时，只要预览仍在渲染即可继续，无需主动切换前台。

收到 WINDOW_HIDDEN 时，先读 details.reason 和 preview_get_state.visibility，再处理对应条件：

| reason | 处理 |
| --- | --- |
| other-module | 需要显示剧情预览时，在授权范围内用 preview_control(showPreview=true) 切回 Story；preview_capture 自身不会切换模块 |
| window-hidden | 最小化时恢复窗口；完全遮挡时按目标宿主的渲染条件判断。3.0 宿主说明提到，Studio 启动后才启用 MCP 时，完全遮挡可能阻止渲染 |
| 其他原因 | 查当前宿主 guide-preview-testing，按分离窗口、调试占用、面板遮挡或目标未显示等具体原因处理 |

恢复条件后，重试对应预览动作并读回位置或画面。仍失败时保存 reason、窗口状态和最小调用，记录受影响的未验项，继续可用的工程读写。窗口恢复通常不需要重连 MCP；连接本身出错时再按连接恢复流程处理。

## 构建与导出

build_read(view="config") 核 scheme、设置和 revision。平台、ZIP、加密、debug、Steam、Web 资源 URL、Android 选项属于方案；作品名、版本、图标、Android 包名和运营统计跨方案共享。当前 MCP 修改当前方案，创建／切换方案使用获准原生界面。临时 debug 设置按[确认流程](mcp-workflow.md#宿主确认)执行并恢复，正式产物使用对应正式设置。

**3.0 桌面系统**：先读 build_read(view="toolchain").desktop.supportedSystems，并核 build_read(view="config") 的目标配置，再用 set_desktop_systems 携带 revision 选择。schema 可保存 win32-x64、darwin-arm64、darwin-x64、linux-x64 的子集，保存选项不证明当前机器可构建。按当前 supportedSystems 和 dry-run 安排目标；非 macOS 导出的 Mac 产物为 ZIP，Linux 能力另看宿主。资料冲突按[查证流程](research.md#先确认能力再选择做法)核当前接口及返回。导出验包和目标平台运行分别验证。

剧本导出按章节、指令和语言核实际正文及跳过项；文本、CSV、JSON、Ren’Py、Markdown、Word 各使用对应消费格式。导出 JSON 回写前转换为章节格式；Ren’Py 按支持的指令范围验收。章节迁移和游戏构建各用专用流程。

实际构建前审阅 build_start(dryRun=true) 的路径、覆盖和外部动作；当前宿主计划提示登录时会后台注册游戏统计，先处理相关授权。记录 batchId，完成后查 batch.status、日志及真实 artifacts；输出可包含共用 dist/assets，一并保护。

取消自己的 batchId 后等到 cancelled；已结束返回 NOT_FOUND 时按实际终态处理。运行中配置写入 BUSY 则等待结束，再核当前 revision 恢复本轮设置。取消目录单独标记。

缺资源按引用恢复素材，平台依赖查[构建手册](https://docs.avg-engine.com/manual/overview/build)。宿主运行时修复需要重新构建游戏，再验相关行为。Steam、[运营统计](https://docs.avg-engine.com/manual/overview/game-stats)及密钥仅在任务范围内配置。

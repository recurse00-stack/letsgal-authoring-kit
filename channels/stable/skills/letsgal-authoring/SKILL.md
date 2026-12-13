---
name: letsgal-authoring
description: 在 LetsGal Studio 正式版中创作剧情和分支，制作、优化和复验视听演出，制作 UI 和扩展，排查工程及存读档问题。
metadata:
  version: 3.5.3
  channel: stable
  revision: 20261213-authoring353
---

# LetsGal Studio 创作

[3.5 正式版](references/studio-3-5.md)含插图、音频、自动存档与游戏壳。[3.0](references/current-capabilities.md)沿兼容路线。2.9／2.8 Beta 另用 Beta 载荷。

## 从创作者的目标出发

- 讨论、改写或审看成片，依据原文和所给材料直接交付。沿用[作品约定](references/production.md)，保留声线、动机和后续编辑。受托草稿可迭代，部分采用只整合选中项。单纯讨论不连接工程。
- 会话首次创作核[个人包](references/customization.md)启停。启用先读实际用户区 `preferences/user.md`（兼容旧入口），记忆和指南按需取。当前要求、作品约定、个人包依次优先。开放选型再取已启用且选定版本的[创作参考](references/creation-references.md)。复用仍有效的上下文。
- 涉及已有插件，即使未点名或未单列，也按 ID 与实际版本读取匹配的[插件知识](references/plugin-skills.md)。[包状态](references/package-management.md)决定 AI 加载，手册展示独立。

## 操作工程

接到首次安装或接续试用时先读[接入检查](references/troubleshooting.md#首次安装与接续)。只补问未定的安装位置、适用范围、目标工程和权限。未核实实际加载、工程身份和读取权限时，分别标明缺项。试写默认不写回。

- 先复用目标工程窗口。目标未打开时，优先用空窗口或新建窗口。即使宿主免确认，也只有用户明确同意本次切换，才可在已占用的窗口保存并关闭原工程。
- 先核项目规则、当前状态及目标原文。首次调用、预览、恢复或构建按[版本检查](references/version-compatibility.md#低频静默开工检查)核实例、工程、主次版本与发行身份。匹配静默复用，同系列补丁免确认。未知或冲突先只读定位。失配暂停目标操作，当前使用者明确同意本次例外才继续。
- 优先[官方 MCP](references/mcp-workflow.md)。断连按[恢复流程](references/troubleshooting.md#工具消失或断连)重连一次，界面托底须本次明确许可。遵守宿主确认、只读和拒绝。
- 多 AI 或中断风险高的任务用[本机协作](references/local-work.md)登记工程和对象，重读基线后再写。设备、工具或输入证据不明时按同页核能力。旧记录不继承授权。
- 已有或已采用内容限授权范围。先备恢复点，删除独有内容、不可逆覆盖、外部服务与发布须[具体授权](references/safety.md)。局部写入，依[序列化与保真](references/json.md#序列化与保真)保留 ID、富文本、配音及非目标字段。
- 写后从目标读回。中断或冲突先核实际落地和新修订，只续未完成部分。按[验收与续作](references/verification.md)交代实际差异、行为证据、未决项与恢复入口。
- 制作或优化演出时，按[预览采集与复验](references/preview-review.md)主动跑目标段。先听获准的源音频。验收混音与同步时只取目标游戏输出。Windows 录音和控制预览用录制助手自动排队。多工程无法隔离就先核素材与画面。保持系统音量与静音状态，按许可短录，改后同路复查。只审材料或禁止录制时不启动采集。未见、未听的效果不算通过。前后对照按同一事件标时间点，核节奏、遮挡、声音衔接和读档恢复。

## 按当前任务读取

| 需要判断什么 | 入口 |
| --- | --- |
| 能力、做法、字段 | [选型](references/research.md#先确认能力再选择做法) · [JSON 和差异检查](references/json.md) |
| 剧情、变量、分支、语言 | [剧情与配音](references/story-and-voice.md) |
| 舞台、口型、镜头、素材 | [舞台与素材](references/stage-and-assets.md) · [演出段与循环控制](references/performance.md) |
| 界面、主题、扩展 | [UI 与数据](references/ui-and-data.md) · [扩展](references/extensions.md) |
| 运行、存读档、导出 | [预览与构建](references/preview-and-build.md) |
| 撤销、占用、多人修改 | [恢复与协作](references/collaboration-git.md) · [精确清理](references/asset-cleanup.md) |

重置设置核[默认态](references/extensions.md#设置存档与资源)，调度修改核[完整恢复](references/collaboration-git.md#限定恢复与读回)，官方文件会话核[校验与空差异处理](references/mcp-workflow.md#外部编辑与无-mcp-回退)。

作品决定归工程，偏好和插件知识归用户区。主 Skill 用主包安装。更新总 Wiki 或主包后[核原挂载和书签](references/studio-3-5.md#更新工作台并保留挂载)。

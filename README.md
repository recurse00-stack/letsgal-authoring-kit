# LetsGal Authoring Kit

让 AI 按目标版本协助制作 LetsGal Studio 的剧情、分支、演出、UI、数据和扩展，并保留已有内容、读取相关资料、核对修改结果。这是社区 Skill，不包含引擎、模型、账号或 MCP。

**3.5.2 为 Codex 中的 GPT-6.3 Astra 全新打造。** 从“改一句话”到“接着上次做”，工作台提供六种创作入口。创作者可以按步骤操作，AI 按任务读取独立指引。使用录屏、音频排查演出时，能核对的内容取决于客户端提供的材料。工作台本身不调用模型。

**3.5.2 / 20261212-authoring352**。本包适配 Studio 3.5 正式系列，保留 3.0 正式版和独立的 2.9／2.8 Beta 资料。[已发布版本](https://github.com/recurse00-stack/letsgal-authoring-kit/releases)。

## 版本编号

Skill 的前两位跟随主要适配的引擎系列，第三位用于我们的修复、小功能、约束和同系列适配。例如 Skill 3.0.0、3.0.5 均服务于 Studio 3.0 系列，补丁编号各自递增。

当前总包与 Stable 载荷为 **3.5.2**，Beta 载荷独立为 **2.9.3**，保留 2.8 Beta 兼容路线。安装器显示所选载荷版本。未来适配新的 Beta 主次版本时，Beta 载荷随该系列调整；实际发行身份由运行版本判断，更新偏好不会改变资料选择。

## 开始使用

1. 完整解压包，在 Windows 双击 Install.cmd。

2. 选目标工程对应的 Stable／Beta、实际 Agent 与范围，核目标路径后导入并检查安装。

3. 新会话让 AI 实际读取 letsgal-authoring，核对路径、修订和通道，再连接目标工程。

4. 从[完整剧情练习](docs/wiki/03-story.md)或一次明确范围的改句开始。

[分主题 Wiki](MANUAL.md) · [完整离线 HTML](MANUAL.html) · [目录兼容](COMPATIBILITY.md) · [手动安装／参数](docs/wiki/08-maintenance.md#查阅手动安装与命令行)

普通 Windows 安装不要求 Python、Node 或管理员权限。可选检查脚本需要 Python 3.9+；自动聚合附属包 Wiki 需要 Python 3.10+，总入口为实际用户区的 `workbench/MANUAL.html`。其他系统手动复制所选通道的完整 Skill，并核对实际发现；云端和本机是不同环境。

## 总工作台与独立指南空间

[离线工作台](MANUAL.html)从改稿、分支、演出、声音、存档和中断续作六类任务开始。每项提供可操作的例子和可编辑的需求。复制到自己的 AI 工具后，由你决定是否发送。工作台保留全局搜索、包管理、阅读选版、浏览历史和页内目录。

创作者从“引擎创作”“插件指南”“个性化”进入手册。面向 AI 的编排规则可在“AI 参考”单独查阅。Skill 以任务目标选择过程，按真实版本读取所需约束。可用录音、视频与截图辅助定位视听问题，或用[差异检查](channels/stable/skills/letsgal-authoring/references/json.md#局部修改与读回差异)复核改稿。

兼容资料按[接入规范](docs/wiki/10-workbench-interface.md)自动汇总。旧清单无需重装即可生成基础导览，新清单可以声明简介、推荐入口和分组。主包默认初始化空白“我的个人包”，提供要求、记忆和指南三页；可通过本机工作台编辑、预览、保存或暂停读取。已有正文和启停选择保留，公共包不带私人正文。

自测问题记录见[Wiki 第 7 章](docs/wiki/07-recovery.md#本项目自测问题历史)，包含版本、观察结果与使用提示。AI 操作规则位于对应 Skill 专题。

## 主要能力

Stable 指导已适配 3.0.0 r7：区分普通轨与并行循环轨，提供按轨暂停／继续和停止流程，并说明场景参数预设、调试工作台及重新导出的使用条件。详细用法见[演出练习](docs/wiki/04-performance.md)。

开工前按引擎主次版本与实际 Stable／Beta 身份静默检查，同一目标与任务复用结果。系列或身份不匹配时暂停工程操作，由当前使用者确认本次范围；同系列第三位版本与热修复差异无需确认。更新偏好单独记录，正常匹配不打扰、不反复联网。

设置重置、调度撤销和文件编辑会话均有写前保存、写后核对与精确恢复指导。Beta 同步通用恢复与插件指南读取规则，包含 2.9 翻译逐项处理和 else 检查；各版本专属接口按通道查阅。

人工手册按八个任务主题重写；同一正文生成一份完整离线 HTML。个人偏好和插件指南继续独立保存在实际用户区，不进入公共包；主 Skill 按真实 ID／版本主动读取，即使子包没有列入全局技能列表。

## 使用边界

- **提供内容**：主 Skill、检查脚本、安装工具与人工 Wiki。Studio、模型及 MCP 连接由使用者另行准备。

- **安装范围**：更新和切换处理所选 Skill，并在具备 Python 时刷新本机总 Wiki；卸载将 Skill 移入备份。已有偏好、插件资料和附属包状态保留。引擎、MCP 配置和其他资料的启停状态保持原状。

- **独立附加包**：设计参考与协作等包均为可选安装；符合[接入协议](docs/ADDON-WIKI.md)的包可自动成为总 Wiki 中的独立资料空间。协作附加包单独安装和管理，0.1.3 可从[原发布页](https://github.com/recurse00-stack/letsgal-authoring-kit/releases/tag/v0.2.3)取得。

开始前准备作品备份并设置可写范围，见[使用与备份说明](RISK-NOTICE.md)。数据保存方式见[隐私](PRIVACY.md)，已验证的任务及适用条件见[验证说明](VALIDATION.md)和[宿主范围](HOST-VALIDATION.md)。

[资料来源](SOURCES.md) · [版本记录](RELEASE-NOTES.md) · [问题反馈](https://github.com/recurse00-stack/letsgal-authoring-kit/issues)


## 本机包管理

总 Wiki 提供附属 Skill 与插件指南的启用、暂停、版本选择，以及“暂停时仍显示 Wiki”。管理入口及兼容包接入方法见[包管理说明](docs/wiki/10-workbench-interface.md)。离线 HTML 继续可读，管理服务按需启动。

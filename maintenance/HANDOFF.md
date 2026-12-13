# 维护入口

正式版 3.5.3 / 20261213-authoring353 面向 Studio 3.5，兼容 3.0。Beta 载荷为 2.9.4，面向 2.9 Beta，兼容 2.8 Beta。上一正式发行是 3.5.2。

较早发行的总包与 Stable 载荷为 3.0.5，修订 20261116-r7-workbench：三模块工作台、个人包编辑与包管理保留；r6／r7 用法和定向存读档验证已更新。动态片段读档的镜头状态／画面差异在预览专题与 Wiki 提示。Beta 载荷 2.9.2 / 20261116-workbench；Stable 的新实测结论不转写为 Beta 验证。开工按主次版本与实际发行身份检查，同系列补丁／热修复不单独暂停。

## 固定制作用例

首次接入提示词维护在 docs/wiki/01-start.md 的“交给 Codex 安装和试用”引文中。工作台和三个 ZIP 共用正文。核对 ZIP 时，只允许根目录附带“给 Codex 的提示词.txt”，技能目录内仍须逐文件匹配对应通道清单。

在工具包根目录运行下列命令。准备合成图像需要 Pillow，评分只读核查表。选择全新的绝对路径，把评分表保存在练习输入之外。自测只用独立样本，不在实际作品上试写。

```text
python -B maintenance/run_creator_benchmark.py --prepare <外部新目录>
python -B maintenance/run_creator_benchmark.py --template <外部新表.json>
python -B maintenance/run_creator_benchmark.py --grade <本次表.json> --previous <上次表.json>
```

1. 固定模型、环境、权限和统计口径，分别开独立上下文。只交付待测 Skill、任务和练习素材。核对 inputs.json，保留实际答复、调用记录、文件差异与宿主校验结果。模型或工具包任一改变时标清对照变量。
2. 评审者填写 model、kit、environment、protocol，保留 suite 校验值。逐项填写 answer、工具调用名列表 trace、核实的误改数 mis_edits 和本地证据的 SHA-256 值 evidence_sha256。整项未测时移除该项，分母仍为六。两次均按实际任务命令、图像读取、音频播放和脚本校验计数，重复展示同一结果不再计入。
3. line 放完整片段。branch 要有实际编译结果和按选项顺序填写的两条路径文本数组。revision 记录追加状态、原项变化和是否重放。mix 分开判断混音、同步和隔离。reload 区分字段与画面恢复。timing 的画面、声音和相对偏移以秒为单位，延后为正，heard 只记录是否真的听过样本。
4. 首次评分省略 --previous。脚本校验格式并计算差值，不能验证评审者提供的证据是否真实。任务集、执行环境、口径或已测项不同，分开报告。不要把任务正确率与软件检查数相加。

## 任务回归

执行 `python -B maintenance/run_continuity_checks.py` 复验资料、续作、媒体对照、版本检查的隔离启动和准备失败回滚。安装工作台时，文件仍按顺序逐个写入。大批量准备最多同时读回四个输出，先完成全部读回再写版本回执。普通资料编辑与恢复按原顺序同步校验。测试启动耗时时用相同的资料副本和浏览器，分别计首次准备和重开，不把动画时长当作等待时间。

`run_workflow_checks.py --scratch <新绝对路径>` 覆盖两通道读回差异、批量选版、旧指南读者分类、需求复制、导航与打印、分发链接及锚点。纯命令行检查可加 `--contracts-only`，浏览器测试可通过 `--browser-path` 指定本机测试浏览器。升级样本按版本和修订两者比较，源资料须逐字节保留，派生 Wiki 应跟随源资料重建，同时保留替换前的恢复副本。

## 手册生成

MANUAL.md 是导航，docs/wiki/ 为专题正本，manual-layout.json 登记正文顺序、主指南导览、资料分类与旧锚点。wiki.html、wiki.css、wiki-workbench.css、wiki-tasks.js、wiki.js 分别维护页面模板、样式和本地交互。修改正文或前端后执行 `python -B maintenance/build_manual.py`，只检查生成物是否最新时加 `--check`。维护环境需要 Python Markdown；生成的 MANUAL.html 内嵌正文、样式和 JavaScript，不需要 Python、网络或服务端，禁用脚本时仍可完整阅读。

build_workbench.py 只在显式 --user-area 下读取接入清单；个人产物必须新建在公共发行工程外，不能回写 MANUAL.html。字段见 wiki-manifest.schema.json，用法见[资料接入](../docs/wiki/10-workbench-interface.md)。run_wiki_checks.py 使用新的 --scratch 合成夹具目录，按需提供 --browser-path；浏览器检查需 Playwright，仅读取本轮生成代码，不复用个人浏览器会话。

新增公共文件先加入 release-files.json；运行 build_release.py 刷新通道清单与 SHA256SUMS，按 --zip / --archive 创建新候选，不能覆盖已发布附件。Markdown／HTML 本地链接、内容一致性和桌面／窄屏／打印布局需要分别核对。

个人包由 workbench_personal.py 维护固定三页与状态，wiki-personal.js 提供编辑和保存；仅在用户区补缺失文件。Markdown 解析使用随包 Marked，来源和许可见 vendor/marked；页面继续通过统一清理器呈现。run_personal_checks.py 覆盖初始化、旧入口、编辑冲突、状态、导航与服务退出，使用新的隔离 --scratch 目录。离线阅读与本机编辑的连接状态同步；候选中不得嵌入真实个人正文。

## 通道与验证

shared-skill-files.json 只列完整通用文件，先审阅差异再用 sync_shared_skill.py --apply。其余专题按段评估，不能整份跨版本覆盖。受影响检查器使用真实 CLI 验证；安装器使用新的隔离目录核安装、重复安装、切换、备份和个人区。原生宿主、SDK、模型行为、页面布局与静态检查分别报告，具体范围见[验证说明](../VALIDATION.md)。

## 公开边界

个人偏好与插件指南只从实际用户区读取，不能进入公共源、包或测试夹具。原始宿主返回、私人审阅说明、恢复包与工作过程留所属维护工程；公共内容保持读者可直接使用的说明。旧版有效知识按版本保留；退出使用的正文从历史发行或内部原文备份追溯，不在现用正文追加互相冲突的更正。


包管理包含本机管理服务、统一包外登记、启停/选版和暂停时展示；原协议兼容。新注册清单与维护检查见 docs/PACKAGE-MANAGEMENT.md 和 maintenance/run_package_checks.py。个人登记、载荷和测试证据留在用户区或内部任务，不进入发行白名单。

## 桌面入口与图标

完整版成功安装到用户区后，使用 Windows 的当前用户桌面目录。传入其他用户根时只认该根下已有的 Desktop。未安装运行库、首次只读启动、检查或卸载 Skill 时不新建桌面入口。安装界面默认选中，命令行可用 -NoDesktopShortcut 跳过，用 -DesktopShortcut 恢复。跳过只影响创建，不删除已有入口。启动目标是安装区的 pythonw.exe 和 current/portable.py。图标源为 maintenance/authoring.svg，浏览器和工作台引用同一图形。Windows 图标由该源生成，存入 authoring.ico.b64。改图时同步更新 Install.Desktop.ps1 中的摘要。独立 Skill 保持原通道修订。

## 本地视听复验候选

按需读取两个通道的 references/preview-review.md。运行 python -B maintenance/run_av_checks.py，覆盖本地回放、拒绝、目标漂移、音频缺失等情况。隔离用例不代表当前宿主通过。Windows 录音和 FFmpeg 属于可选环境组件。两份脚本与指引均列于通用文件清单，交互测试见 run_workflow_checks.py。

接入复验覆盖稳定版和 Beta 通道的选包检查、已有目录保护、新会话重新发现、只读状态及目标身份、正文复制与转接退出。更新转接脚本时须同步核对两份 capture_preview.py 的文件摘要列表和已支持的旧转接。不要把本机 MCP 地址、工程 ID 或个人配置写入公开包。

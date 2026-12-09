# 在飞书使用 InsightFlow MultiAgent

网页入口为 **工程中心 → 用户与空间 → 飞书机器人**。飞书连接器默认关闭，工作台可独立运行。本地验收使用合成消息、临时 PostgreSQL 库及模拟飞书投递端，无需应用密钥或付费模型。

## 本地验证

在项目根目录的 PowerShell 执行以下命令。PostgreSQL 集成测试沿用项目现有的临时库 fixture，需要本机测试管理员可创建数据库；每个用例只清理自己创建的随机测试库。

```powershell
$env:DS_TEST_POSTGRES='1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_feishu.py tests/test_feishu_transport.py
```

覆盖 SDK 事件解码、并发重推、可撤销绑定、同空间私聊隔离、文件登记、确定性均值查询、报告 V1→V2 和发送超时恢复。报告修订集成用例使用确定性分析替身及实际报告渲染、产物校验和版本存储。涉及 SDK 的解码用例需安装下述可选依赖。

```powershell
cd frontend
npm.cmd run build
npm.cmd run test:e2e -- feishu.spec.ts
```

## 接入自己的企业自建应用

1. 确保工作台的 PostgreSQL 平台账号、Worker 和试点工作空间自动选源已经启用。渠道收发、幂等和绑定记录复用平台元数据表 `ds_platform.records`，使用独立键前缀 `channels/feishu/`。既有平台库无需执行新迁移。
2. 项目根目录执行以下命令，创建仅在本机使用的配置。将 `FEISHU_ENABLED` 改为 `true`，填写该应用的 App ID、App Secret 和允许的 tenant key。可选群 ID 填到 `FEISHU_ALLOWED_CHAT_IDS`；留空时只接收单聊。密钥由连接器读取。

   ```powershell
   Copy-Item config/feishu.env.example .env.feishu
   .\.venv\Scripts\python.exe -m pip install -c requirements.lock lark-oapi==1.7.3
   .\scripts\feishu.ps1 -Action Check
   ```
3. 在飞书应用后台启用机器人。订阅 `im.message.receive_v1`，开通 `im:message.p2p_msg:readonly` 和 `im:message:send_as_bot`。群聊另需 `im:message.group_at_msg:readonly`，交互卡片另订阅 `card.action.trigger`。报告附件使用应用身份权限，在搜索模式为「权限名称」时搜索「获取与上传图片或文件资源」（`im:resource`）。后台如果提供独立的上传权限，也可只开通 `im:resource:upload`。接收入站文件需按消息资源接口要求开通相应的读取权限。确定可用范围并发布应用版本。[接收消息](https://open.feishu.cn/document/server-docs/im-v1/message/events/receive.md) · [上传文件](https://open.feishu.cn/document/server-docs/im-v1/file/create.md) · [读取资源](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message-resource/get.md)
4. 在本机启动连接器，等待出站连接建立，在飞书后台保存长连接订阅。使用 Docker 时先构建基础应用镜像，再启动可选渠道。每个应用只运行一个活动接收进程。

   ```powershell
   .\scripts\feishu.ps1 -Action Start
   # 正常停机：在另一窗口执行
   .\scripts\feishu.ps1 -Action Stop
   ```

   ```sh
   docker compose build api
   docker compose --profile feishu up -d --build feishu
   ```
5. 用自己的工作台账号生成绑定码，私聊机器人发送“绑定 空格 绑定码”。网页确认机器人给出的身份尾号后，就可以提问。绑定码有效期十分钟。绑定以应用和租户中的用户为单位；切换工作空间后可以重新绑定，旧绑定的投递将重新校验身份。

## 常驻菜单和交互卡片

在「事件与回调」的事件配置添加 `application.bot.menu_v6`，在回调配置选择长连接并添加「卡片回传交互」`card.action.trigger`。在「机器人 → 机器人自定义菜单」选择悬浮菜单，按下表添加子项。每个子项的响应动作选「推送事件」，填入对应的事件 ID，再创建应用版本并发布。 [飞书菜单事件](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/application-v6/bot/events/menu) · [飞书卡片交互](https://open.feishu.cn/document/feishu-cards/configuring-card-interactions)

| 一级菜单 | 二级菜单 | 事件 ID |
| --- | --- | --- |
| 查数据 | 查看数据字段 | `ds_overview` |
| 查数据 | 沿用上次分析 | `ds_followups` |
| 做报告 | 用上次结果出报告 | `ds_report_latest` |
| 做报告 | 选择数据出报告 | `ds_report` |
| 做报告 | 领取最新报告 | `ds_claim` |
| 做报告 | 领取历史版本 | `ds_reports` |
| 做报告 | 修改指定版本 | `ds_revision` |
| 会话 | 查看最近任务 | `ds_recent` |
| 会话 | 新建分析会话 | `ds_new` |
| 会话 | 使用帮助 | `ds_help` |

「沿用上次分析」从当前会话最近一条成功且含分析证据的任务生成追问。「用上次结果出报告」显示所选分析，并在确认后复用它生成 HTML。「领取历史版本」按标题和版本号展示当前会话的报告，选中后尝试投递对应附件。

任务完成后，如果分析生成了已验证的 PNG 图表，结果卡会直接显示最多两张图表，可随对话查看；图片只来自已登记的 chart 产物，上传失败时退回文字结果，不影响分析交付。任务完成后可以展开相关数据和执行步骤。点「接着问」会在同一会话提交新任务，同一个按钮的重复回调复用首次执行。可选筛选目前覆盖已验证的 Olist 客户州分组结果。对旧客户端可在连接器配置设置 `FEISHU_RICH_CARDS=false`，重启后新任务改用兼容卡片。

新版结果卡会渲染答复里的加粗、标题、列表与代码。澄清后生成的追问会参考原问题和本轮已确认的数据，最多显示三条。Olist 结构概览、已保存的数据字段和可编辑排名报告也可提供追问。点按追问时会重新检查数据授权和版本。

如果客户端暂未显示输入框上方的原生菜单，在机器人私聊发送「菜单」，或点击新结果卡底部的「快捷菜单」，即可打开相同的快捷操作。

## 群聊多用户

机器人可以加入白名单群，服务多位成员。当前推荐流程：

1. 在飞书开放平台开通 `im:message.group_at_msg:readonly`、`im:message:send_as_bot` 和 `card.action.trigger`，发布应用版本。
2. 把机器人拉入目标群，获取群的 `chat_id`，写入 `.env.feishu`：
   ```text
   FEISHU_ALLOWED_CHAT_IDS=oc_xxx
   FEISHU_GROUP_REPLY_MODE=group
   FEISHU_GROUP_PROGRESS=long
   FEISHU_GROUP_REPORTS=false
   FEISHU_GROUP_MENTION=true
   FEISHU_GROUP_MAX_ACTIVE=2
   ```
3. 每位成员先在工作台生成绑定码，再私聊机器人发送「绑定 绑定码」，并在工作台确认。
4. 成员在群内 @机器人提问。

行为：

- 每位成员使用自己的绑定身份、工作空间和独立会话；同一群内多人提问不会串上下文。
- 最终答案在群内回复原消息，并 @ 提问人。
- 报告附件默认私聊；群内卡片提供「领取报告附件」按钮，只有原提问人可操作。
- 未绑定成员 @机器人时，群内会收到绑定指引；不会创建任务。
- `FEISHU_GROUP_REPLY_MODE=private` 可恢复“群内受理、私聊交付”的旧行为。
- `FEISHU_GROUP_REPORTS=true` 才会把报告附件发到群里，仅建议用于公开/合成数据群。
- 群 ID 必须在 `FEISHU_ALLOWED_CHAT_IDS` 中；不在白名单的群消息会被忽略。

## 使用和运维

- 私聊直接输入问题，默认自动选源；发送“新对话”另开会话。绑定后收到的文件进入自己的会话。群内必须 @机器人；每位成员需先完成绑定，最终答案在群内回复并 @ 提问人，报告附件默认私聊。
- 生成报告后，引用报告卡片或附件说出修改要求。原版与修订版都能在网页的同一会话中打开。澄清可回复卡片或选择卡片上的来源按钮。引用任务回复发送“取消任务”或“重新运行”会关联原任务。
- 报告生成后会发送文件到飞书私聊，结果卡也可点「领取报告附件」。私聊回复某份报告的卡片或附件并发送「领取报告」，可以重新领取该版本。直接发送「领取报告」会领取当前对话的最新版。领取复用已生成文件。
- 飞书 IM 上传文件上限为 30 MB。若卡片提示附件上传权限未生效，请在飞书开放平台为当前机器人开通「获取与上传图片或文件资源」应用身份权限，发布后重新领取。设置 `FEISHU_LINKS_ONLY=true` 可改用工作台交付。设置 `WORKBENCH_PUBLIC_BASE_URL` 为用户可访问的企业 HTTPS 地址后，卡片会附登录后打开的链接。 [飞书上传文件接口](https://open.feishu.cn/document/server-docs/im-v1/file/create)
- 平台管理员在“飞书机器人”区域查看最近心跳、待投递和待核对数。受理与最终答复独立持久化。发送响应丢失时按照同一 UUID 重试；接近平台去重窗口后进入待核对状态。先核对聊天中是否已经收到，再选择“重投已有结果”。重投不重新调用 Agent。[飞书回复去重规则](https://open.feishu.cn/document/server-docs/im-v1/message/reply.md)
- 正式启用前用自己的测试租户做一次单聊、群内 @、文件上传、卡片按钮、手机打开报告和撤权验证。模拟环境覆盖内部交付链，真实权限、客户端预览、平台限流和端到端延迟需在该租户测量。

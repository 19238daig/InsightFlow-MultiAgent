# 部署与恢复

## 独立演示

README 中的 `demo_stack.py init/up/check` 会建立独立数据库、API、Worker 与 Nginx HTTPS。它使用合成销售数据，默认没有付费推理密钥。只读访客不能创建任务或修改资源，默认空间任务配额和文件大小上限较小。

初始化只运行一次。生成的随机密码、证书和配置均在私有 `.runtime` 目录。对外演示应替换为可验证的域名证书，并使用账号平台和受限网络入口。

## 启用租约模式

先停止 API、MCP 任务入口与所有 Worker，同时备份数据库与工作目录。使用平台管理员连接执行加法迁移：

```powershell
python scripts/setup_leases.py
python scripts/setup_checkpoints.py
```

所有实例统一配置：

```dotenv
PLATFORM_ENABLED=true
WORKER_MODE=leased
CLUSTER_STORAGE_ID=studio
WORKFLOW_CHECKPOINT_BACKEND=postgres
WORKER_LEASE_SECONDS=60
WORKER_MAX_ATTEMPTS=3
WORKER_CONCURRENCY=1
```

每台机器的 DS_WORKSPACE 必须挂载同一受限共享文件系统，支持原子重命名与可靠文件锁。本机挂载路径可不同，相对路径、内容和共享存储标记须一致。使用同一工作目录的 API 和 Worker 不能混用 single/leased 模式。

运行身份只需要相应元数据 schema 的 DML 权限。管理身份不提供给 Agent。生成代码只看到选定输入，不获得模型密钥、工作目录或 Docker socket。

## 备份恢复

```powershell
python scripts/demo_stack.py backup --directory .runtime/demo --bundle .runtime/demo/backup
python scripts/demo_stack.py init --directory .runtime/restore --project insightflow-restored --port 18444
python scripts/demo_stack.py restore --directory .runtime/restore --bundle .runtime/demo/backup
python scripts/demo_stack.py up --directory .runtime/restore
```

恢复仅允许全新项目和全新数据卷。数据库与文件归档校验通过后恢复共享存储标识，清除登录令牌和执行租约，将 running 任务标为 interrupted。

恢复后的应用账号仍使用备份来源密码；新初始化生成的应用账号密码不会覆盖备份中的用户哈希。备份包含敏感账号哈希和业务文件，只应保存在受限位置。

## 故障演练

`scripts/smoke_leased_cluster.py` 使用独立、无模型密钥的合成演示项目，对已核实的测试协调器注入暂停，验证 token 递增接管、旧执行拒绝发布、会话顺序及真实 Docker 沙箱。它不应指向工作数据库。

```powershell
python scripts/smoke_leased_cluster.py run
```

演练暂时使用专用测试 runner 与较短租约。恢复正常演示前将私有 env 的 `DEMO_LEASE_SECONDS` 改回 60，再用 `demo_stack.py up` 恢复标准 Worker 入口。

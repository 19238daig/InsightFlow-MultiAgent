# 隐私与发布规则

该仓库从经过筛选的当前源码建立全新 Git 历史，没有继承旧仓库历史。

公开内容为代码、空凭据模板、合成测试用例和保留许可证的上游参考。上游设计技能 CSV 是公开参考目录；用户分析数据集不在仓库中。

以下内容保留在本机，不随该仓库上传：

- 实际 `.env`、API 密钥、数据库密码、OAuth / JWT 私钥及账号凭据。
- KB、input、datasets、data、local、testing_dataset 中的用户资料。
- state、memory、report、script_output、.runtime 中的会话、记忆、报告、日志、证书、备份和运行账本。
- 个人环境说明、历史业务快照、真实模型实验结果，以及依赖本机账号的 live 浏览器测试。
- 依赖目录、构建输出、Git 元数据和旧提交历史。

## 后续发布

```powershell
git status --short
git add <需要提交的源码路径>
python scripts/check_publication.py
git diff --cached --stat
```

检查针对实际暂存区 Git 对象。自动扫描识别受限路径、数据文件、常见密钥模式及本机已知秘密值；仍应审阅将要提交的内容，避免将真实数据粘贴到代码、测试、文档或 issue。

如误传凭据，应先在签发方撤销或轮换，再清理完整历史。只删除当前文件不能撤回已暴露的秘密。

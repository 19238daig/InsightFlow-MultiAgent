# 可选 Olist 数据源

数据集不随仓库提供。自行准备 CSV 后，将本机 `.env` 的 `DB_DATASET_DIR` 指向该目录，再按 `db/README.md` 使用管理 CLI 导入。

示例元数据使用 `olist` 只读来源及 `sellers_restricted` 受限来源。客户数按 customer_unique_id 去重；商品金额、运费、支付金额分别定义口径。明细先分别按订单预聚合，再连接，避免金额扇出。

来源、表范围、查询身份和工作空间授权都须明确配置。管理密码不进入 Agent 上下文、SQL 文件、报告或日志。

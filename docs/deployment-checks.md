# 部署检查与恢复演练

PR 的前端任务运行仓库中的 Node 交互测试。MySQL 部署任务启动临时 Compose 环境，检查网关、服务和页面，使用演示客户验证版本隔离。临时环境故意不给对话模型配置凭证，并将 Embedding 指向不可用的本机地址。已购版本仍应通过关键词检索回答。任务还会导出数据库，恢复到临时库后核对迁移版本和业务表可读性。

部署工作流会检查公开网关。若服务器使用仓库内的 SSH forced command，需要在目标主机用新版 `deploy/receive-xwp.sh` 替换现有脚本，发布脚本才会在切换当前版本标记之前执行新版检查并在失败时回滚应用镜像。版本回滚沿用已有数据库。迁移执行前应保留可恢复的备份。

## 备份与恢复演练

在部署主机上设置当前版本对应的 Compose 环境，再备份 MySQL 和检索参数文件。保存目录应在发布目录之外，并定期把备份复制到独立的受保护存储。

```bash
cd /opt/ainew-xwp/current
export DEPLOY_SHA
DEPLOY_SHA=$(cat revision)
export COMPOSE_PROJECT_NAME=ainew-xwp
export COMPOSE_FILE=docker-compose.yml:deploy/compose.xwp.yml
export COMPOSE_ENV_FILES=/opt/ainew-xwp/.env
backup="/opt/ainew-xwp/backups/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p /opt/ainew-xwp/backups
bash /path/to/repository/deploy/backup.sh "$backup"
bash /path/to/repository/deploy/verify-backup.sh "$backup"
```

备份目录包含压缩的数据库导出、存在时的参数文件和完成标记。演练把数据恢复到自动命名的临时 MySQL 库，核对后删除临时库。实际故障恢复时，先停止业务写入，将备份导入一个新的空 MySQL 库，核对迁移版本与订单、知识、授权数据，再让该版本应用连接恢复库。若有参数文件，用备份替换新环境的 `/data/retrieval_settings.json`，随后重新部署并运行冒烟检查。模型密钥与部署配置单独备份。

## 产品与版本上线准备

管理员从「工单后台 → 产品与授权」创建产品和版本，在订单管理接口查询订单号，并从知识资料页取得资料编号。将订单关联到一个版本，将知识资料关联到一个或多个适用版本。新资料上传和工单知识草稿可直接指定适用版本，并使用指定版本的客户视角预览是否命中。未关联资料仅供管理员查看。已存在的业务订单和资料需要显式建立关联，系统只为已知演示订单和未改动的演示资料补齐演示关系。

客户在工作台查看购买记录。可咨询权限取决于有效订单和当前服务期。存在多个可咨询版本时，客户需要选择本次咨询范围。回答只展示该版本资料的摘录，资料不足时可转人工。

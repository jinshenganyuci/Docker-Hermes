# 部署 Hermes 全能版

适用于 Linux 上的 Docker Engine 和 Docker Compose v2。以下命令在同一个 Bash 会话中以 root 执行。镜像包含 Gateway、Webapp、定时调度器、内置三档速度补丁及 TigerVNC / Xfce。模型 API、消息渠道等第三方服务的凭据需自行配置。

## 可选的 WeChat Native

微信功能已在构建阶段装入镜像。已有基础 Compose 的用户在备份后执行 `docker compose pull hermes && docker compose up -d hermes` 即可获取新版。微信默认关闭，首次启用前请查看[配对和权限说明](https://github.com/jinshenganyuci/WeChat-Native/blob/main/extensions/wechat-native/README.md)。旧版外挂用户须保留设备和账本，先按同一文档迁移挂载。

## 全新安装

把仓库中的 `compose.yaml` 和 `scripts/init.sh` 复制到专用目录，保留 `scripts/` 层级。后续命令均在包含 `compose.yaml` 的目录执行。将运行数据与源码工作区分开，便于升级和备份。

1. 拉取镜像。私有 GHCR 包需先用具有包读取权限的账号登录 `ghcr.io`。如需固定版本或摘要，在部署目录的 `.env` 中只设置 `HERMES_IMAGE` 为完整镜像引用。使用已加载的本地镜像时可跳过拉取。

   ```bash
   docker compose -f compose.yaml config --quiet
   docker compose -f compose.yaml pull
   ```

2. 将 `my-login` 换成自己的 Webapp 用户名，然后按提示输入两次强密码。此账号独立于 Linux 账号。脚本拒绝操作已有的 `data` 或 `workspace`，也会拒绝同名符号链接。密码由标准输入传给 Hermes，别把它写到命令行、Compose 或终端历史中。

   ```bash
   bash scripts/init.sh my-login
   docker compose -f compose.yaml up -d --pull never
   docker compose -f compose.yaml ps
   ```

3. 等待首次启动完成，在宿主机访问 [中文面板](http://127.0.0.1:9120/)，使用刚设置的账号登录。在设置里添加模型提供商、API 密钥和默认模型。打开对话右侧的「屏幕」，按需启动虚拟桌面，再试一次接管与交还。

脚本使用 `10000:10000` 为新目录和配置文件设置属主。镜像保留官方入口，初始化完成后由 `hermes` 用户运行服务。Webapp 在容器内监听 `0.0.0.0:9120`，宿主机仅发布 `127.0.0.1:9120`。默认时区为 `Asia/Shanghai`，可同时调整 Compose 中的 `TZ` 和 `data/config.yaml` 中的 `timezone`。

## 访问与验证

在宿主机检查服务状态。待 `/api/status` 中的 `gateway_running` 与 `auth_required` 均为 `true`，匿名访问 `/api/sessions` 应返回 `401`。首次启动可能需要几分钟。

```bash
curl -fsS http://127.0.0.1:9120/api/status
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:9120/api/sessions
docker compose -f compose.yaml exec -T -u hermes hermes hermes computer-use screen status
```

在其他电脑上可通过 SSH 本地端口转发访问同一地址。使用 HTTPS 反代时，在宿主机将反代目标指向上面的回环地址，保留原始 Host，正确转发协议及 WebSocket 升级请求。核对 `/api/ws` 和 `/api/display/ws` 都可用。将 `data/config.yaml` 的 `webapp.public_url` 改成浏览器实际打开的 HTTPS 源地址，包含非标准端口。只把网关实际看到的可信代理来源 IP 加入 `dashboard.trusted_proxies`，保留已有的 `dashboard.basic_auth`。不要直接发布 VNC、Docker 套接字或未认证的应用端口。

## 已有数据和版本更新

已有安装请先停机备份，保留原 `data/` 和 `workspace/`，不要运行初始化脚本。确认部署目录只使用一份有效的 Compose 文件。现有容器由其他 Compose 项目管理时，先停掉旧实例，避免两个网关同时读写同一份数据库或重复执行任务。

从带外挂补丁的版本迁入时，移除覆盖容器源码的旧挂载。新模板只挂载 `./data` 到 `/opt/data`、`./workspace` 到 `/workspace`。核对已有文件的属主与 Compose 里的 `HERMES_UID`、`HERMES_GID` 一致，保留自定义时区和入口设置。确认 `webapp.enabled` 已启用、`webapp.host` 为 `0.0.0.0`、`webapp.port` 为 `9120`，并配置了登录认证。

后续更新镜像时，记下原镜像的固定引用并完成备份，再执行以下命令。若使用离线镜像，先导入新镜像并调整 `HERMES_IMAGE`，跳过拉取。

```bash
docker compose -f compose.yaml pull
docker compose -f compose.yaml up -d --pull never
```

迁移前停止源实例，整目录复制 Compose、隐藏文件、`data/` 和 `workspace/`，保留数字属主和权限。备份包含登录凭据、密钥、会话、任务和桌面浏览器数据，应加密保存。离线迁移另需准备目标架构的镜像。容器重建后重新打开「屏幕」即可恢复桌面功能，重建前请保存窗口中的工作。反向代理和证书需在新主机单独配置。

## 首次设置中断

若脚本已经创建了新目录和 `data/config.yaml`，但登录设置失败，确认镜像可用、配置可写后，可单独设置密码。以下命令会设置或重置登录凭据，仅在确实需要时使用。检查完成前保持应用停止。

```bash
set +x
docker compose -f compose.yaml stop hermes
(
  set -euo pipefail
  unset new_password
  IFS= read -r -s -p 'New Webapp password: ' new_password
  printf '\n'
  test -n "$new_password"
  printf '%s\n' "$new_password" | docker compose -f compose.yaml run --rm -T --no-deps --pull never hermes \
    webapp password --username my-login --password-stdin
) && docker compose -f compose.yaml up -d --pull never
```

若启动失败，先检查登录配置和目录权限，再查看本机容器日志。分享日志前请移除用户信息、访问地址、令牌及其他敏感内容。

# Docker Hermes

[![Desktop builds](https://github.com/jinshenganyuci/Docker-Hermes/actions/workflows/desktop.yml/badge.svg)](https://github.com/jinshenganyuci/Docker-Hermes/actions/workflows/desktop.yml)

以 [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) 的稳定版 Desktop 为基础，构建独立维护的 **full-r3** 全能镜像。单容器保留官方 Gateway、Webapp、定时调度与虚拟桌面入口，提供 `linux/amd64` 和 `linux/arm64` 两个版本。本项目与上游官方发行版独立。

## 首次使用

在 Linux 部署目录中放置 `compose.yaml` 和 `scripts/init.sh`，保留目录层级。使用 root 执行下面的命令。登录密码由初始化脚本交互读取，密钥可在登录后通过面板配置。

```bash
docker compose pull
bash scripts/init.sh my-login
docker compose up -d --pull never
```

打开 [本机中文面板](http://127.0.0.1:9120/)，在对话的右侧选择「屏幕」。宿主机仅监听回环地址，公网使用需要配置 HTTPS 反向代理和 WebSocket。数据仅保存在同目录下的 `./data` 和 `./workspace`。已有实例请跳过初始化，先冷备，参阅[部署、迁移与故障恢复](docs/DEPLOY.md)。

- 镜像地址为 `ghcr.io/jinshenganyuci/docker-hermes:latest`。可通过 `HERMES_IMAGE` 指定完整镜像及标签，或用摘要锁定版本。
- 版本标签示例为 `v1.0.4-full-r3`，另提供 `sha-<前 12 位提交号>`。上游更新可重用项目提交，建议生产环境锁定镜像摘要。
- 使用其他版本的外挂补丁时，先移除覆盖 `/opt/hermes` 下 Python 文件的旧挂载。新镜像内置补丁，运行时不需要源码、域名白名单或额外的速度开关。

## 功能

| 类别 | 镜像内的支持 |
| --- | --- |
| 日常助手 | Webapp、Gateway、定时任务、中文界面初始化 |
| 桌面与浏览器 | TigerVNC、Xfce、Chromium、CUA、剪贴板工具、中文字体 |
| 文档与多媒体 | LibreOffice、Pandoc、PDF、Tesseract 简繁英 OCR、FFmpeg、语音库 |
| 集成 | 消息桥、Matrix、MCP、检索、语音与本地推理工具等 |

账号、第三方服务及模型权重需自行配置。镜像不含个人数据。不要挂载 Docker 控制套接字或公开 VNC 端口。

### 速度选择

在对话输入栏打开模型菜单，将鼠标悬停在模型上，可选择「快速」或「Ultrafast」。两者关闭即为 Normal。没有域名、模型名或模型系列白名单，也不强制启用加速。

| 设置 | OpenAI 兼容的 Responses 和 Chat Completions 请求 |
| --- | --- |
| Normal | 清除速度覆盖，不添加 `service_tier` |
| Fast | `service_tier=priority` |
| Ultrafast | `service_tier=ultrafast` |

原生 Anthropic Fast 沿用 `speed=fast`。其他协议的实际传参由对应适配器决定。服务商可以拒绝、降档、忽略或另行计费。请以服务端返回和账单为准，选择档位不会赋予上游账户任何新权限。

## 构建和检查

默认基底固定在已测的 v1.0.4 Desktop。Actions 会自动解析最新稳定发行版，要求同名 desktop 清单包含两个 Linux 架构。一次工作流中的各项检查使用相同的上游摘要。手工构建可以用 `--build-arg DESKTOP=...` 提供完整的版本与摘要。

```bash
docker build --progress=plain -t hermes-full:local .
python3 -B -m unittest discover -s tests -v
docker run --rm --network none --user hermes --tmpfs /opt/data:uid=10000,gid=10000 \
  -e TEST_IN_RAM=1 --entrypoint python -i hermes-full:local -Bu - < image/test_tiers.py
```

安装上游依赖需要联网。补丁层使用 `RUN --network=none`，校验四个文件的原始和修改后 SHA-256，并运行模拟 HTTP 自检。216 次请求覆盖 3 种提供商入口、9 个模型、2 种 API 和 4 次连续档位选择，包含切回 Normal。测试另检查 11 组路由、随机模型别名和菜单能力。测试不需要真实 API 密钥。

## 自动化与人工审核

[Desktop builds](https://github.com/jinshenganyuci/Docker-Hermes/actions/workflows/desktop.yml) 在 main 更新及每天 UTC 02:17、14:17 触发。计划任务在上游摘要和当前提交已发布时跳过重建，已有同一上游的待审修复也会跳过。手动运行提供三种模式。

| 模式 | 行为 |
| --- | --- |
| `release` | 常规构建。两种架构测试都通过后上传已验证镜像并核对多架构清单 |
| `check` | 仅执行官方基底预检、双架构构建和测试，不访问 AI 或发布 |
| `repair-drill` | 临时模拟上游校验失败，真实调用修复服务并在独立环境重测。会产生 API 用量，不开 PR，不发布 |

常规预检或构建中的速度补丁失败时，工作流中止发布。只有确认是补丁或速度测试问题才调用 AI。下载、软件源、磁盘等故障需单独排查。AI 仅收到四份上游文件中相关代码片段、现有补丁、断网测试和筛选过的诊断。模型返回有限的文本替换，无法提交任意路径或修改测试。另一个无 AI 密钥的任务重算哈希，在两个架构上断网重测。两种架构结果一致后，独立任务只能向 `repair/...` 分支提交补丁及两份哈希清单，创建**草稿 PR**。候选未通过时不发版，也不合并。维护者需检查全部差异、确认 PR 检查并手动合并。合并触发全新的主分支构建，两种架构必须再次通过。

### 仓库管理员设置

在仓库 Settings → Secrets and variables → Actions 中添加以下仓库 Secrets。只有主分支的修复步骤会读取这些值。服务需提供兼容 Responses 的 HTTPS 端点。

| Secret | 用途 |
| --- | --- |
| `SUB2API_BASE_URL` | API 基础地址，包含版本路径 |
| `SUB2API_API_KEY` | 专用服务凭据 |
| `SUB2API_MODEL` | 修复模型 |
| `SUB2API_REASONING_EFFORT` | 推理强度 |

仓库 Actions 需允许创建 PR。日常工作流默认只读，修复建议与重测没有发布权限，开 PR 的任务不执行模型代码。发布使用 GitHub 临时令牌的包写入权限。普通 PR 只运行独立的只读检查，无修复密钥。首次发布后检查 GHCR 包可见性。请勿在 issue、日志或构建参数中粘贴凭据。

## 上游与授权

镜像包含上游项目、第三方程序及其各自的许可。补丁引用的 Hermes Agent 源码遵循上游许可证，详见 [上游仓库](https://github.com/NousResearch/hermes-agent)。本仓库不分发用户的配置、会话或模型密钥。

上游许可证与 OAuth 注意事项见 [LICENSE.upstream](LICENSE.upstream)。如需 Google OAuth，请注册并配置自己的客户端，不得复用上游的客户端身份。

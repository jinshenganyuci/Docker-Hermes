# Docker Hermes

[![Desktop builds](https://github.com/jinshenganyuci/Docker-Hermes/actions/workflows/desktop.yml/badge.svg)](https://github.com/jinshenganyuci/Docker-Hermes/actions/workflows/desktop.yml)

以 [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) 的稳定版 Desktop 为基础，构建独立维护的 **full-r3** 全能镜像。单容器保留官方 Gateway、Webapp、定时调度与虚拟桌面入口。本项目与上游官方发行版独立。

> 微信 0.18.3 对应 Hermes 1.1.2。请在 [Desktop builds](https://github.com/jinshenganyuci/Docker-Hermes/actions/workflows/desktop.yml) 确认发布成功后再升级。所有自动构建、测试和发布仅面向 `linux/amd64`。

## 首次使用

在 Linux 部署目录中放置 `compose.yaml` 和 `scripts/init.sh`，保留目录层级。使用 root 执行下面的命令。登录密码由初始化脚本交互读取，密钥可在登录后通过面板配置。

```bash
docker compose pull
bash scripts/init.sh my-login
docker compose up -d --pull never
```

打开 [本机中文面板](http://127.0.0.1:9120/)，在对话的右侧选择「屏幕」。宿主机仅监听回环地址，公网使用需要配置 HTTPS 反向代理和 WebSocket。数据仅保存在同目录下的 `./data` 和 `./workspace`。已有实例请跳过初始化，先冷备，参阅[部署、迁移与故障恢复](docs/DEPLOY.md)。

- 镜像地址为 `ghcr.io/jinshenganyuci/docker-hermes:latest`。可通过 `HERMES_IMAGE` 指定完整镜像及标签，或用摘要锁定版本。
- 版本标签示例为 `v1.1.2-full-r3`，另提供 `sha-<前 12 位提交号>`。上游更新可重用项目提交，建议生产环境锁定镜像摘要。
- 使用其他版本的外挂补丁时，先移除覆盖 `/opt/hermes` 下 Python 文件的旧挂载。新镜像内置补丁，运行时不需要源码、域名白名单或额外的速度开关。

## 内置 WeChat Native

微信通道、中文管理页、主动发送和原生例行任务投递已随镜像分发。使用原有基础 Compose 的实例，可在备份后直接升级，保留现有 `./data` 与 `./workspace`。无需克隆仓库、编译前端或另挂插件。

```bash
docker compose pull hermes && docker compose up -d hermes
docker compose exec -T hermes cat /opt/hermes/.wechat-native-builtin  # 应输出 1
```

微信默认关闭。主档案打开「连接 → 消息平台 → WeChat Native」可查看[首次配对说明](https://github.com/jinshenganyuci/WeChat-Native/blob/main/extensions/wechat-native/README.md)。首次使用需要兼容的手机端、配对文件和明确授权，主动发送与例行任务投递还需独立的投递密钥。官方 Weixin 和原有定时任务可继续使用。旧版外挂用户请按文档保留设备与账本，移除旧的程序挂载后再升级。

主档案会话可以自动归入微信项目，群和好友档案的会话直接列在侧栏。聊天过程提示由原有管理页控制，单聊的原生“正在输入”需要手机端 Hook 和守护进程均支持 0.9.0。升级容器不会更新手机端。

### 微信 0.18.3

本次宿主兼容版本升至 epoch 7，协议为 `1.0.0-draft.15`。请先备份，再拉取新镜像并重建容器，保留原有挂载、配对、群授权和定时任务。网页热更新只支持宿主合同相同的业务包。原有功能无需更换手机端或重新配对，处理好友申请需要手机端 `0.16.0`。

长任务运行时，同一发言人在同一档案、同一会话里补发的文字和图片会在授权复核后进入当前轮。已发出的模型请求或工具调用会继续执行。当前轮结束时尚未读取的补充消息会按原顺序另起一轮。

### 群智能体

1. 核对手机在线、配对有效、唯一管理员已登记。主配置启用 `gateway.multiplex_profiles: true`，环境变量 `GATEWAY_MULTIPLEX_PROFILES` 优先。修改后重启网关。
2. 在 `default` 打开「连接 → 消息平台 → WeChat Native → 群智能体」，核对完整群 ID 后授权，创建独立群档案，选择模型并开启。群内包括管理员在内的所有人都走群档案，成员会话彼此隔离。私人操作请转至管理员私聊或主智能体。
3. 普通群友每次提问都要微信原生 @ 机器人。仅管理员在同群引用机器人发言可以省略 @。刚提问后的普通群消息不会触发回复。正式回复的第一段文字默认引用当前问题。
4. 新群默认只开放对话。群成员可以消耗模型额度，请先核对费用和可用空间。按[群资源配置说明](https://github.com/jinshenganyuci/WeChat-Native/blob/f6b246691c6239cd64af1c2d0115b1d0e0874720/extensions/wechat-native/GROUPS.md)在「群资源服务 → 来自主智能体」逐项选择「绑定并放行」，只开放适合全群公开的资源。群档案只保存引用。主档案的服务配置变化后需重新核对放行。仍可在高级选项手动配置。
5. 普通成员原生 @ 后发送 `/new` 或 `/reset` 仅重置自己的当前会话。好友私聊可以直接发命令，原有历史保留。

**撤销群授权会不可逆删除群专属档案、会话、缓存和审批，包括手动指定的已有档案。** 仅停用某个服务请点「撤销放行」。回退镜像前需确认没有待处理的群档案清理，回退无法恢复已删除的数据。

管理员在 Hermes 主智能体 `default`、已登记的微信私聊和未开启群智能体的已核验管理员群聊中，可按授权向其他好友或群投递、使用收藏和创建微信定时任务。群内回复对全群可见。好友、其他群成员和委派子任务无权代发、读取管理员收藏或创建微信定时任务。针对有效配对，未设置 `WN_DELIVERY_SCOPE` 且没有历史策略时，Hermes 端默认允许管理员外发。此前明确关闭的设置仍有效。若设置该变量，仅 `confirmed` 允许外发。手机端仍需对当前配对单独授权。

### 从 WebUI 更新微信插件

1. 首次先更新 Docker 镜像并用新镜像重建容器，保留原挂载。登录主智能体 `default`，进入「连接 → 消息平台 → WeChat Native → 微信插件」。核对镜像内置、当前选择和运行中版本。
2. 点击「检查更新」。只在有兼容的签名版本时点击「升级微信插件」。镜像固定更新来源和验签公钥，校验签名、内容及兼容性并预加载。手动更新只切换 Python 业务模块，不会修改仓库锁文件或触发镜像构建。
3. 网关短暂重启后核对「运行中版本」。网关关闭或未配对时只会暂存，下次启用后加载。若一直等待，可点击「重新应用插件」。存在上一版时可点击「回滚到 v…」，重启后再次核对运行版本。配对、聊天和账本保留。
4. 页面提示「本次需要更新 Docker 镜像」时，按正常镜像升级流程更新。WebUI、宿主、调度适配、协议或数据兼容约定有变化时需更新镜像。手机端另行更新。详见[插件更新与回滚说明](https://github.com/jinshenganyuci/WeChat-Native/blob/f6b246691c6239cd64af1c2d0115b1d0e0874720/extensions/wechat-native/UPDATES.md)。

### 定时任务和独立 MCP

管理员本人在 `default` 的实时微信私聊中新建、修改或恢复定时任务时，验证当前回合的入站凭证和管理员身份后，无需在网页确认 `schedule_edit` 审批卡。WebUI 发起的操作（包括接管微信历史会话）仍按原规则审批。群内指令、独立好友与群档案、委派子任务和后台任务均不享受这项私聊豁免。无需关闭全局审批。升级前已超时的操作不会自动重放，请先查看任务状态再决定是否重试。

支持在 Hermes 1.0.8 和 1.1.1 上签发的任务。旧任务仍须通过签名、当前配对和任务定义校验。编辑时在任务锁外核验收件人，若期间任务已变更或删除，请刷新后重试。

任务执行完成不代表微信已送达。检查任务的 `last_status`、`last_delivery_error` 和当次运行的 `delivery_outcome`。即使另一路投递成功，微信发送失败也会保留。遇到不确定的回执，请先核对再补发。

自动报告仍发往原目标。独立 stdio MCP 需要专用的 `WN_MCP_OWNER_TOKEN` 才能以管理员身份执行，单设 `WN_MCP_ENABLED` 无法授权。预览工具只创建草稿。详见[本次锁定版本的说明](https://github.com/jinshenganyuci/WeChat-Native/blob/f6b246691c6239cd64af1c2d0115b1d0e0874720/extensions/wechat-native/README.md)。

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

## 从 GHCR 升级、验证与回退

适用于已按本仓库 `compose.yaml` 部署的单服务实例。以 root 在原项目目录用 Bash 执行。**不要重新初始化，也不要删除 `data` 或 `workspace`。** 升级会重建容器，请先保存桌面工作，避开定时任务并暂停其他写入。用 `df -h .` 确认有足够空间存放镜像、冷备和恢复副本。

### 1. 备份并升级

先给运行中的镜像加本地标签，再拉取新版。下载期间服务仍在线。记下打印的 `.rollback-ghcr-…` 目录。要指定版本，可把`export` 中的镜像地址换成完整版本标签或 `@sha256:…` 摘要引用。

```bash
(
  set -euo pipefail
  export HERMES_IMAGE=ghcr.io/jinshenganyuci/docker-hermes:latest
  dc=(docker compose -f compose.yaml)
  [[ $("${dc[@]}" config --images) == "$HERMES_IMAGE" ]]
  [[ -d data && ! -L data && -d workspace && ! -L workspace && -f data/config.yaml ]]
  cid=$("${dc[@]}" ps -q hermes)
  [[ -n $cid ]]
  b=$(mktemp -d ./.rollback-ghcr-XXXXXXXX)
  echo "备份目录 $b"
  docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$cid" > "$b/project"
  [[ $(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$cid") == "$(pwd -P)" ]]
  docker inspect -f '{{.Image}}' "$cid" > "$b/image-id"
  docker image tag "$(<"$b/image-id")" "hermes-rollback:${b##*-}"
  "${dc[@]}" pull hermes
  trap 'docker start "$cid" >&2' EXIT
  "${dc[@]}" stop hermes
  [[ $(docker inspect -f '{{.State.Running}}' "$cid") == false ]]
  cp -a compose.yaml data workspace "$b/"
  if [[ -f .env ]]; then cp -a .env "$b/"; fi
  touch "$b/ready"
  trap - EXIT
  "${dc[@]}" up -d --no-deps --force-recreate --pull never hermes
  echo "当前选择 $HERMES_IMAGE"
)
```

冷备失败会尝试启动原容器。只有带 `ready` 的目录可用于回退。备份包含账号、密钥和会话，请私密保存，并另做异机备份。保留本地 `hermes-rollback` 标签，回退期内不要清理镜像。

### 2. 验证服务

等启动完成后执行。容器应持续运行，`gateway_running` 和 `auth_required` 应为 `true`，匿名访问会话接口应返回 `401`。若自行更改了端口，请同步调整检查地址。

```bash
docker compose -f compose.yaml ps
docker inspect -f '{{.Config.Image}} {{.Image}} restarts={{.RestartCount}}' "$(docker compose -f compose.yaml ps -q hermes)"
curl -fsS http://127.0.0.1:9120/api/status
curl -sS -o /dev/null -w '\n匿名会话 HTTP %{http_code}\n' http://127.0.0.1:9120/api/sessions
```

用原账号登录[面板](http://127.0.0.1:9120/)，检查历史会话、定时任务、速度菜单和「屏幕」实时画面。遇到异常，在本机查看 `docker compose -f compose.yaml logs --tail 100 hermes`，分享前请脱敏。

**验证成功即可结束。** 如更改了版本选择，请按文末说明保存。只有需要回退时才执行下一节。

### 3. 仅在需要时回退版本和数据

新版可能迁移数据库。以下命令会将两个持久目录一起恢复到冷备时刻，升级后的写入保留在 `upgraded/`，不会自动合并。使用原来的 `compose.yaml`，不要同时修改挂载路径。按提示输入第 1 步的完整相对目录。每份备份只执行一次，遇错先检查目录状态。

```bash
(
  set -euo pipefail
  read -r -p '备份目录（含 ./） ' b
  [[ $b =~ ^\./\.rollback-ghcr-[[:alnum:]]{8}$ && ! -L $b && -f $b/ready ]]
  [[ -d data && ! -L data && -d workspace && ! -L workspace ]]
  cmp compose.yaml "$b/compose.yaml"
  export HERMES_IMAGE="hermes-rollback:${b##*-}"
  project=$(<"$b/project")
  old=$(<"$b/image-id")
  [[ -n $project && -n $old ]]
  dc=(docker compose -p "$project" -f compose.yaml)
  [[ $("${dc[@]}" config --images) == "$HERMES_IMAGE" ]]
  [[ $(docker image inspect -f '{{.Id}}' "$HERMES_IMAGE") == "$old" ]]
  mkdir -m 700 "$b/restore" "$b/upgraded"
  cp -a "$b/data" "$b/workspace" "$b/restore/"
  "${dc[@]}" stop hermes
  live=$("${dc[@]}" ps -q hermes)
  [[ -z $live ]]
  mv data workspace "$b/upgraded/"
  mv "$b/restore/data" "$b/restore/workspace" .
  "${dc[@]}" up -d --no-deps --force-recreate --pull never hermes
  echo "回退后请保存 HERMES_IMAGE=$HERMES_IMAGE"
)
```

**保存版本选择并重复第 2 步。** 上述 `export` 只在命令块内生效。验证通过后，将选定的 `HERMES_IMAGE=完整镜像引用` 添加或更新到项目根目录的 `.env`，保留其他配置。`data/.env` 用于应用密钥。用 `unset HERMES_IMAGE` 后执行 `docker compose -f compose.yaml config --images` 核对。使用回退标签时继续加 `--pull never`，再次升级时才拉取 GHCR。

## 构建和检查

手工构建默认使用官方 `latest-desktop`，请用 `--pull` 刷新标签。自动回归和发布每轮只解析一次上游最新稳定版，再按该版本的 Desktop 标签和不可变摘要构建。任一步骤找不到镜像、校验失败或发现补丁不兼容，均停止推进。

```bash
docker build --pull --platform linux/amd64 --progress=plain -t hermes-full:local .
python3 -B -m unittest discover -s tests -v
docker run --rm --network none --user hermes --tmpfs /opt/data:uid=10000,gid=10000 \
  -e TEST_IN_RAM=1 --entrypoint python -i hermes-full:local -Bu - < image/test_tiers.py
```

安装上游依赖需要联网。补丁层使用 `RUN --network=none`，校验四个文件的原始和修改后 SHA-256，并运行模拟 HTTP 自检。216 次请求覆盖 3 种提供商入口、9 个模型、2 种 API 和 4 次连续档位选择，包含切回 Normal。测试另检查 11 组路由、随机模型别名和菜单能力。测试不需要真实 API 密钥。

## 自动检测、独立审核与发布

[Desktop builds](https://github.com/jinshenganyuci/Docker-Hermes/actions/workflows/desktop.yml) 在 main 更新及每天 UTC 02:17、14:17 运行。定时任务解析最新稳定版，锁定官方 Desktop 摘要并确认存在唯一的 Linux AMD64 镜像。最新标签与版本标签指向同一个单架构清单，且平台、提交、上游摘要和功能标签全部匹配时，跳过重建。同一上游已有待处理修复 PR 时也会暂停重复提案。

| 手动模式 | 行为 |
| --- | --- |
| `release` | 自动构建、测试、独立 AI 审核。需要修复时走机器人 PR，合并后重新构建并再次审核，最后发布 GHCR |
| `check` | 检查现有补丁、微信兼容性和AMD64 镜像，失败即停。无 AI 调用、PR 和发布 |
| `repair-drill` | 在临时副本里模拟校验值和档位映射错误，真实调用 AI 修复和独立审核，执行AMD64 完整测试。会产生 API 用量，不创建 PR、不合并、不上传 GHCR |

手动运行时将 `expected_sha` 和 `expected_desktop` 留空。它们用于自动交接，若提供则必须与当前提交和解析到的完整上游引用同时匹配。

### 可选的 Debian 发布交接

当发布提交在末尾注明 `Debian-AMD64: sha256:<已验证的官方 Desktop 摘要>` 时，工作流仍然先解析上游最新稳定版。推送或手工运行时，若摘要变化就停止。匹配时在两台独立 amd64 运行器分别构建，比较三份补丁文件并执行原有独立审核。常规发布时主构建保留一份 `tested-amd64` 归档。全部检查通过后，由 Debian 下载并核对归档、提交、上游摘要和插件锁，验证镜像后再上传 GHCR，回拉验证通过后再更新版本标签和 `latest`。

后续定时检查发现上游摘要变化，或后续提交没有该标记时，由 GitHub Actions 自动发布经过审核的 AMD64 镜像。

### 自动修复的范围

1. 只有断网预检识别到速度补丁不兼容时才提议修复。AI 收到四份上游文件的速度相关片段、参考补丁、自检用例及筛选过的诊断，返回局部文本替换。它不能修改测试、Dockerfile、工作流或微信代码。下载、依赖安装、完整构建、微信或其他测试失败会阻断后续写入。
2. 自动修复时，两台独立的 Linux AMD64 运行器分别重新生成补丁前后的哈希，运行离线预检、完整镜像构建、216 次模拟 HTTP 请求、冒烟测试和内置 WeChat Native 的发现、Gateway 与模拟投递。微信运行时、前端、定时任务、镜像依赖和 Compose 覆盖安装都使用本轮解析的同一份官方 Desktop 摘要。两个运行器必须交付完全相同的补丁和两份哈希清单。
3. 仅修复路径会创建同仓 `repair/...` 草稿 PR。通过 `workflow_dispatch` 在该提交显式启动只读检查并等待指定运行通过，避免依赖机器人发出的普通 PR 事件。独立的第二次 AI 请求重新审阅补丁和上游源码。只有明确批准本次候选 SHA-256、问题列表为空才可继续。常规发版同样必须通过 AI 审核。
4. 只允许本次生成的机器人 PR 自动转正、合并。合并任务重新核对分支、父提交、文件树、三份文件内容、审核摘要和 GitHub 检查。人工 PR 不会被自动合并。GitHub 合并接口只锁定 PR head，合并前复查 main，合并后核对两个父提交、文件树和 main 指针。并发变化可能已生成合并提交，此时停止发版。
5. 机器人合并后显式派发新的 `release`，锁定合并 SHA 和原上游摘要。它必须重新通过测试和独立审核，且不能递归发起修复。发布任务仅上传已验证的镜像，回拉核对后，将同一份 AMD64 镜像清单用于版本、提交和 `latest` 三个标签，逐一确认摘要与已测试镜像相同。父流程成功派发不代表子流程已完成，子流程链接见 Actions 摘要。

### 失败与恢复

Sub2API 未配置、超时、非 200、截断、拒绝、结果不明确、摘要不符或检查未通过时均不放行，不自动降级或忽略错误。已生成的 PR 留作排查。先在 Actions 找到首个失败任务，确认原因并解决后再发起一次新的运行。同一摘要存在失败草稿时，检查差异后关闭过期草稿再重新运行。避免只重跑后半段任务。合并后构建失败时保留已合并的代码，重新验证成功前不会提升正式标签。

如需手工复现某次通过检查的构建，可用 `--build-arg DESKTOP=...` 指定那一轮完整的官方镜像引用。微信插件始终按锁文件选择源码，上游 Hermes 更新不会自动改变插件提交。

### 仓库管理员设置

在仓库 Settings → Secrets and variables → Actions 中添加以下仓库 Secrets。只有主分支控制流程的修复和审核步骤会读取这些值。服务需提供兼容 Responses 的 HTTPS 端点。

| Secret | 用途 |
| --- | --- |
| `SUB2API_BASE_URL` | API 基础地址，包含版本路径 |
| `SUB2API_API_KEY` | 专用服务凭据 |
| `SUB2API_MODEL` | 修复与审核模型 |
| `SUB2API_REASONING_EFFORT` | 推理强度 |

仓库 Actions 需允许创建 PR。仓库临时令牌按任务分别授权创建 PR、派发检查、正常合并和写包，无需个人令牌，不跳过分支保护。修复、审核和构建任务均无推送与发布权限。普通 PR 只执行只读检查。纯补丁 PR 由基线脚本按 SHA 读取三个常规文件，独立重建哈希，断网测试，不执行 PR 中的工作流或构建脚本。首次发布后检查 GHCR 包可见性。请勿在 issue、日志或构建参数中粘贴凭据。

## 上游与授权

镜像包含上游项目、第三方程序及其各自的许可。补丁引用的 Hermes Agent 源码遵循上游许可证，详见 [上游仓库](https://github.com/NousResearch/hermes-agent)。本仓库不分发用户的配置、会话或模型密钥。

上游许可证与 OAuth 注意事项见 [LICENSE.upstream](LICENSE.upstream)。如需 Google OAuth，请注册并配置自己的客户端，不得复用上游的客户端身份。

## 微信源码与构建

微信插件只在 [WeChat-Native](https://github.com/jinshenganyuci/WeChat-Native) 维护。镜像构建时按 [wechat-native.lock.json](wechat-native.lock.json) 中的完整提交号匿名下载，验证插件目录的 Git tree、含路径和执行权限的 SHA-256 清单、插件版本和协议版本。运行时不下载微信代码，也不需要 GitHub 凭据。镜像内的 `/opt/hermes/wechat-native.lock.json` 可用于核对来源。不要在这里复制、提交或修改插件目录。

镜像内置的微信基线由维护者明确指定后手动更新。WebUI 手动切换的兼容业务包只影响本实例。微信仓库推送、Hermes 官方更新和定时构建均不更新插件锁，也不跟随微信分支头。自动兼容检查继续使用已验收的提交。

更新时先在源码仓库通过测试并确认提交可公开读取。在本仓库运行 `python3 -I -B ci/fetch_wechat_native.py --update <完整的40位提交号>`，核对锁文件差异，再执行兼容检查。回退时恢复上次通过验证的锁文件，重新构建镜像。已有容器回退应使用上一个已验证的镜像摘要并保留原数据和备份。

临时检查可运行 `python3 -I -B ci/fetch_wechat_native.py --output extensions/wechat-native`，复核使用 `--verify extensions/wechat-native`。此目录仅作测试，已从 Git 和构建上下文排除。目录内容不同会报错并保留原样。离线构建的可选归档格式见 [说明](ci/source/README.md)，离线和在线使用同样的校验，均不回退到分支头或旧副本。

构建、独立检查和覆盖安装使用同一份经锁文件验证的源码。0.18.3 已内置 Hermes 1.1.2 的宿主适配与网关测试。镜像把全部 14 份上游原件按相对路径保存在 `/opt/wn-upstream/`。内置检查从原件重新生成适配文件，逐项与安装结果比对。宿主文件仍需匹配已审查的摘要和唯一修改位置。

## 六项独立兼容检查

| 检查 | 验证范围 | 失败处理 |
|---|---|---|
| `speed-patch` | 只在解析出的官方 Desktop 摘要上校验四个上游文件、速度补丁和 216 个模拟请求 | 只有原有预检能标记可修复故障，AI 仍只可提交速度补丁及两份哈希文件 |
| `wechat-runtime` | 在原版 Desktop 上仅挂载两个项目归类适配文件，验证插件发现、授权、原生消息、媒体、配对、好友和群成员隔离、群资源授权与直发、进度与项目归类 | 检查 WeChat-Native 的运行时接口 |
| `wechat-ui` | 仅在原版前端解析冻结依赖，再断网运行 UI 补丁幂等检查、路由测试、至少 45 项 React 配对、好友绑定刷新、插件更新、群管理、进度与投递组件测试（含 7 项群管理）、5 项侧栏群标识测试和 4 项例行任务组件测试 | 检查 Webapp 接入点及组件，任何跳过均失败 |
| `wechat-cron` | 在临时目录生成七个定时任务覆盖文件，单独验证原生审批、不可变字段、调度预览、历史签名、并发编辑、收件人、群投递和草稿 | 检查定时任务适配层 |
| `image-dependencies` | 构建 `full` 阶段，检查官方 Python 环境、原生库、桌面工具、Office、OCR、字体和媒体处理 | 检查上游环境及镜像附加工具 |
| `integrated-image` | 对最终镜像核对锁文件、14 份原版宿主文件备份、14 份运行时文件和前端资源，验证内置插件、签名版本预加载、群引用、群资源直发与撤权、投递失败记录、连续插话、管理员私聊定时任务与 WebUI 审批隔离、至少 671 项回归、真实 Gateway 与模拟手机 | 任一失败禁止推进镜像 |

每轮只从 Hermes 官方最新正式发布解析一次 Desktop 版本和不可变镜像摘要，排除预发布与草稿。六项检查和可选 Compose 覆盖安装共用这份摘要。上游文件变化时明确报错并暂停推进，待审查后更新适配层。禁止回退到历史镜像或跳过暂停草稿用例。历史数据、工作区和证书的迁移验证仍保留。

主构建沿用原有速度修复和候选重建流程。四个组件检查不依赖速度预检，矩阵中单个失败不会取消其他检查。所有组件、整镜像及同版覆盖安装必须通过，才能继续审核与发布。`review.yml` 仍然只有一个 `test` 作业。

本地可将 `DESKTOP` 设为带标签和完整摘要的官方镜像，用 `bash ci/compat.sh <检查名>` 逐项复现。`integrated-image` 还使用 `ci/build.sh` 规定的版本、平台、仓库和临时目录变量。检查脚本仅构建和验证，不执行推送。

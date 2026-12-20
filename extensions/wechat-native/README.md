# WeChat Native

这是 Hermes Gateway 的可选个人微信通道。它使用独立的平台标识 `wechat_native`，复用启动智能体的模型、速度、会话、记忆和工具。官方 Weixin 和其他渠道可以照常使用。只使用根目录的 `compose.yaml` 时不会挂载此扩展。安装扩展不需要更换数据库、增加容器或开放新端口。

## 适用范围

需要一台已经配对的手机，运行兼容的 WeChat Native 手机服务，提供 HTTPS `/v1`、双向 TLS、账号绑定、SSE、事件分页和 ACK、动作回执及媒体接口。这里仅发布 Hermes 客户端。手机端程序和配对文件由设备所有者另行准备。官方微信扫码登录凭证不能用于本扩展。

- 私聊和已验证的群内提及按人授权。默认仅接收管理员私聊。支持文字、图片、原生 GIF、普通文件、视频、引用以及手机端微信语音转文字，回复不生成语音气泡。
- 微信收藏工具只接受管理员当前微信私聊。发送结果不确定时只补查原动作。不要把清空账本用作重试手段。
- 自动创建好友档案使用 Hermes 原生的提供方及模型继承，并勾选共享密钥和账户。Hermes 按原生规则镜像可共享的服务凭据并共享登录账户，可能包含模型以外的服务凭据。新档案可能使用主账户额度。轮换后请按 Hermes 的规则核对已有档案。插件不自行复制密钥。
- 好友的会话、记忆、档案、工具和 MCP 审批独立。每人使用不同的专属档案。不要绑定存有其他人历史记录的档案。自动创建时从空工具集开始，手工档案也要通过权限检查。禁止终端、文件、代码执行、电脑操作、例行任务、连接、委派、浏览器和外部插件。MCP 须逐个审核，使用独立凭据。共享服务账户不等于操作系统级隔离。

## 准备版本

在 Linux Docker Engine 和 Compose v2 环境下，先按[原部署说明](../../docs/DEPLOY.md)完成基础安装。保留整个 `extensions/wechat-native/` 目录，以下命令从包含根 Compose 文件的目录执行。已有实例不要重新初始化。

选择完整的 Docker-Hermes 镜像摘要。兼容性检查覆盖 Docker-Hermes v1.0.4-full-r3 和官方 Desktop v1.0.8。精确的测试摘要见[独立检查](../../.github/workflows/wechat-native.yml)。上游基线通过不代表任意派生镜像或后续版本均可用。下面示例为已发布的 v1.0.4-full-r3。

```bash
ext=extensions/wechat-native
image=ghcr.io/jinshenganyuci/docker-hermes@sha256:2380d81d3f59a44a1e078062b2ccb91639318c006e18c9cef32d2f3f08bf4b9a
release=wechat-01
docker pull "$image"
bash "$ext/scripts/check.sh" "$image"
bash "$ext/scripts/prepare.sh" "$image" "$release"
python3 -B "$ext/tests/check_release.py" "$release"
```

检查在断网容器中运行，使用临时证书、模拟手机和本地模拟模型。准备脚本校验上游源文件摘要，在一次性容器中按上游锁文件下载构建依赖，然后断网编译管理页和绿色会话图标。只把运行文件放到 `./wechat-native-private/releases/<版本名>/`。脚本不会重启服务、改写已准备的版本或读取用户的配对目录。若有源码不匹配，保留上一对镜像与扩展，不要跳过校验。

## 配对与启动

1. 冷备 `./data/`、`./workspace/` 及已有的 `./wechat-native-private/`。在维护窗口中停止同一手机的旧消费者，核对最后 ACK、未完成动作、绑定代次和权限。每个手机绑定只运行一个消费者。多实例会竞争游标和手机端授权名单。
2. 以容器用户为属主创建独立目录。以下命令用于全新配对，示例 UID/GID 与根 Compose 一致。

   ```bash
   install -d -m 0700 -o 10000 -g 10000 ./wechat-native-private/{device,state}
   ```

   通过可信渠道将配对服务签发的 `binding.json`、`ca.pem`、`client.pem`、`client.key` 放入 `device/`，使用普通单链接文件，属主同上，权限 `0600`。绑定对象只含 `ledger_id`、`installation_id`、`account_id` 和正整数 `binding_epoch`。严禁提交这些文件、事件账本、消息或缓存。设备目录在容器中只读，账本目录可写。
3. 在主档案已有的 `data/config.yaml` 中按键合并以下配置。保留已有渠道、模型及插件，并确认 `plugins.disabled` 中没有本扩展。多档案托管是 Gateway 全局选项，启用前先核对同一实例的其他档案。

   ```yaml
   plugins:
     enabled:
       - wechat_native
   platforms:
     wechat_native:
       enabled: true
   gateway:
     multiplex_profiles: true
   ```

4. 在根部署目录的私有 `.env` 中配置下列变量。请把示例地址换成容器可达且与证书匹配的手机 HTTPS 地址。不要将密钥或口令放入 URL。扩展、用户插件和平台开关均开启，且本地配对文件校验通过后，才注册业务能力。

   ```dotenv
   WN_ENABLED=1
   WN_ENDPOINT=https://phone.example.invalid:8443
   WN_LIVE_SCOPE=owner_dm
   ```

5. 核对配置并在维护窗口启动。覆盖文件固定使用准备版本时记录的同一镜像摘要。已有容器会重建，其他渠道在重建期间也会短暂断开。

   ```bash
   bash "$ext/scripts/compose.sh" "$release" config --quiet
   bash "$ext/scripts/compose.sh" "$release" up -d --pull never
   ```

在「连接 → 消息平台 → WeChat Native → 管理」中核对设备状态，按准确的微信 ID 将自己绑定为管理员。管理员固定使用 `default`，不能将旧的非默认管理员自动改绑。先以管理员私聊测试。需要好友使用时，在管理页授权并将 `WN_LIVE_SCOPE` 设为 `authorized`，再通过同一覆盖文件重建。该设置允许已授权人的私聊和共同群中的真实提及。

## 升级、停用和恢复

每次换镜像都使用新版本名执行完整检查和准备，保留旧版本。检查配对证书、账号绑定、权限以及已审批的 MCP。目录迁移或凭据变更可能要求重新批准 MCP。新旧实例不要并行使用同一个手机绑定。

- 修改开关后需要重建容器。`WN_ENABLED=0` 停止注册，但使用覆盖文件时仍挂载扩展资产并要求配置路径。
- 完全停用时从主档案插件和平台配置中仅移除本扩展，恢复此前的多档案设置，使用原先锁定的基础镜像执行 `docker compose -f compose.yaml up -d --pull never`。保留数据与配对账本。
- 回滚到上一套扩展时，使用对应版本的脚本和版本名运行 `compose.sh`。不要将旧运行文件挂到新镜像，也不要通过恢复过期账本重新投递历史消息。

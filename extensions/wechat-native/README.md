# WeChat Native

这是 Hermes Gateway 的可选个人微信通道。它使用独立的平台标识 `wechat_native`，复用启动智能体的模型、速度、会话、记忆和工具。官方 Weixin 和其他渠道可以照常使用。插件、Webapp 和调度逻辑已内置，默认关闭。沿用现有 Compose、数据库、容器和端口。

## 适用范围

需要一台已经配对的手机，运行兼容的 WeChat Native 手机服务，提供 HTTPS `/v1`、双向 TLS、账号绑定、SSE、事件分页和 ACK、动作回执及媒体接口。这里仅发布 Hermes 客户端。手机端程序和配对文件由设备所有者另行准备。官方微信扫码登录凭证不能用于本扩展。

- 私聊和已验证的群内提及按人授权。默认仅接收管理员私聊。支持文字、图片、原生 GIF、普通文件、视频、引用以及手机端微信语音转文字，回复不生成语音气泡。
- 微信收藏工具只接受管理员当前微信私聊。发送结果不确定时只补查原动作。不要把清空账本用作重试手段。
- 自动创建好友档案使用 Hermes 原生的提供方及模型继承，并勾选共享密钥和账户。Hermes 按原生规则镜像可共享的服务凭据并共享登录账户，可能包含模型以外的服务凭据。新档案可能使用主账户额度。轮换后请按 Hermes 的规则核对已有档案。插件不自行复制密钥。
- 好友的会话、记忆、档案、工具和 MCP 审批独立。每人使用不同的专属档案。不要绑定存有其他人历史记录的档案。自动创建时从空工具集开始，手工档案也要通过权限检查。禁止终端、文件、代码执行、电脑操作、例行任务、连接、委派、浏览器和外部插件。MCP 须逐个审核，使用独立凭据。共享服务账户不等于操作系统级隔离。

## 内置版升级

先按[部署说明](../../docs/DEPLOY.md)备份已有实例，尤其是 `./data` 和工作区。使用基础 Compose、跟踪 `latest` 的实例，在原部署目录执行以下命令。固定旧摘要的实例须先选用带内置标记的新版镜像。已有实例不要重复初始化。

```bash
docker compose pull hermes && docker compose up -d hermes
docker compose exec -T hermes cat /opt/hermes/.wechat-native-builtin
docker compose ps hermes
```

输出 `1` 表示插件和管理界面已内置。无需执行 `prepare.sh`、安装 Node 或增加代码挂载。单独执行 `pull` 不会替换运行中的容器。未配对时可在主档案「连接 → 消息平台」展开 WeChat Native 的首次设置说明。

## 首次配对

1. 先核对手机身份、绑定代次和上次回执。每个手机绑定只运行一个消费者。已有外挂部署请先看文末迁移说明，不能新建空账本替代旧账本。
2. 在现有数据目录建立私有目录。示例为全新配对，使用默认 UID/GID 10000。请按实际容器用户调整。

   ```bash
   install -d -m 0700 -o 10000 -g 10000 ./data/wechat-native-private
   install -d -m 0700 -o 10000 -g 10000 ./data/wechat-native-private/device ./data/wechat-native-private/state
   ```

   将手机端配对签发的 `binding.json`、`ca.pem`、`client.pem`、`client.key` 安全放入 `device/`，属主同上，文件权限 `0600`。使用普通单链接文件。`binding.json` 含 `ledger_id`、`installation_id`、`account_id` 和正整数 `binding_epoch`。严禁提交证书、私钥、账本、消息和缓存。基础 Compose 下设备文件处于容器可写的数据挂载中。如需设备目录只读，可使用文末单独挂载方式。
3. 将下列字段合并进 `./data/config.yaml`，保留原有列表和其他配置。确认 `plugins.disabled` 未禁用本插件。多档案托管是全局开关，启用前核对其他档案。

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

4. 在 Hermes 的 `./data/.env` 合并以下变量。替换成容器可达且匹配证书的 HTTPS 地址，URL 中不要包含秘密或账号。未启用插件、平台开关或未完成设备配对时不会注册收发工具。

   ```dotenv
   WN_ENABLED=1
   WN_ENDPOINT=https://phone.example.invalid:8443
   WN_LIVE_SCOPE=owner_dm
   WN_DELIVERY_SCOPE=owner_only
   ```

5. 执行 `docker compose restart hermes` 并刷新 Webapp。重启期间其他渠道会短暂断开。

在「连接 → 消息平台 → WeChat Native → 管理」中核对设备状态，按准确的微信 ID 将自己绑定为管理员。管理员固定使用 `default`，不能将旧的非默认管理员自动改绑。先以管理员私聊测试。需要好友使用时，在管理页授权并将 `WN_LIVE_SCOPE` 设为 `authorized`，再重启服务。该设置允许已授权人的私聊和共同群中的真实提及。

## 主动发送和例行任务

在设备所有者完成手机端投递配对后，将独立签发的 `delivery.key` 放入 `device/`。文件内容是 32 字节共享秘密的小写十六进制表示，要求普通单链接文件、容器用户属主、权限 `0600`。它必须与手机端该管理员的绑定匹配。缺少授权时主动发送和定时投递会拒绝执行。

- 管理员可在本人微信私聊或 WebUI 主智能体说“搜索通讯录中叫小明的人，只查不发”或“给文件传输助手发一条微信，内容是本周计划”。支持文字、图片、GIF、文件和 MP4。管理员与文件传输助手免二次确认。搜索不会授予好友使用助手的权限。
- 默认 `WN_DELIVERY_SCOPE=owner_only`。其他收件人还要求部署者明确选择 `confirmed`，以及手机端针对当前管理员单独启用外部投递。两者缺一不可。此开关与入站好友授权无关。不要把配对密钥放进环境变量。
- 给其他好友或群发送时，先消除重名，再核对名称、确切 ID、正文和附件。在原对话的另一条文字消息中回复“确认发送 确认码”或“取消发送 确认码”。选择候选本身不会发送，确认单十分钟过期。
- 在主智能体「例行任务 → 结果发送至」勾选 WeChat Native 默认发给管理员，外部收件人须明确选择、确认锁定并保存。管理员微信私聊创建的提醒默认回推该私聊。到点只使用签名绑定的目标，每次执行使用独立的幂等标识，不再按昵称猜测收件人。未授权的全渠道广播和无来源回退不会隐式选择微信。
- 镜像在构建时校验并集成调度程序，适配任务创建、变更、WebUI 身份和回执。v1.0.8 还覆盖暂停草稿保存路径。请勿把这些文件单独复制到原镜像。换手机、管理员或密钥时重新确认受影响的任务。停用前暂停或改投微信专属任务，未知结果只补查。

## 升级、停用和迁移

- 以后按文首两条升级命令拉取并重建。不能让两个实例并行消费同一手机。迁移时一起备份设备文件和事件账本，保持属主与权限，复核 MCP 授权。回滚前暂停或改投仅使用微信的任务，按[基础镜像回滚说明](../../README.md)操作。不要回放旧账本。
- 在 `./data/.env` 设置 `WN_ENABLED=0` 后重启可停止注册。保留配对和账本资料。彻底停用时只移除本插件及平台配置，按需恢复原先的多档案设置。
- 已用旧版 `scripts/compose.sh` 的用户先备份并停止旧实例。切回基础 Compose，解除旧版固定摘要和插件、Webapp、四个调度文件的挂载。同名用户插件会覆盖内置版本，需先备份并移出插件扫描目录。保留所有设备资料、投递密钥和账本。可以将原目录按原权限迁移至 `./data/wechat-native-private/`，或在原 Compose 的 hermes 服务中保留下列两个挂载与路径配置。将旧部署根目录 `.env` 的微信开关、端点和权限设置合并到 `./data/.env`。保留其他环境变量和已有数据挂载。

```yaml
services:
  hermes:
    environment:
      WN_DEVICE: /opt/wn-device
      WN_STATE: /opt/wn-state
    volumes:
      - ./wechat-native-private/device:/opt/wn-device:ro
      - ./wechat-native-private/state:/opt/wn-state
```

旧版独立构建脚本保留给兼容性测试和旧版部署。对已经拉取的精确镜像，可在源码仓库根目录执行 `bash extensions/wechat-native/scripts/check.sh 镜像名@sha256:摘要`。测试使用临时证书、模拟手机和本地模拟模型。内置镜像直接验证随镜像发布的组件，不挂载仓库代码替代它们。

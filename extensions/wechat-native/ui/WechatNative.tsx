import { SiWechat } from '@icons-pack/react-simple-icons'
import { useStore } from '@nanostores/react'
import { useCallback, useEffect, useRef, useState } from 'react'

import { $apiRequestScope, type ProfileScope } from '@/api/client'
import { pluginRest } from '@/api/plugins'
import { StatusDot } from '@/components/status-dot'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { RefreshCw, Search, ShieldCheck } from '@/lib/icons'
import { cn } from '@/lib/utils'
import { $focusedAgentOwner } from '@/store/focused-agent'
import { $settingsScopeProfile } from '@/store/settings-scope'

import { useSettingsOwner } from '../settings/profile-scope'

type Friend = { wxid: string; nickname?: string; remark?: string }
type Binding = Friend & { profile: string }
type Contact = Omit<Friend, 'wxid'> & { target: { id: string; type: string }; is_friend: boolean }
type Snapshot = {
  owner_dm_only: boolean
  sync_pending?: boolean
  online: boolean
  admin: string
  profile: string
  profiles: string[]
  available?: string[]
  reserved?: Record<string, string>
  bindings: Binding[]
}
type Edit = { kind: 'bind' | 'owner' | 'revoke'; friend: Friend; profile: string; previous?: string }
type Server = { name: string; host: string; fingerprint: string; eligible: boolean; approved: boolean }
type Permissions = { tools: string[]; mcp: Server[]; ready: boolean; message: string }

const plugin = 'wechat_native'
const caption = 'text-xs leading-5 text-muted-foreground'
const row = 'flex min-w-0 flex-wrap items-center justify-between gap-2 py-2.5'
const selectClass = 'min-h-9 w-full min-w-0 max-w-full rounded-md border border-border bg-background px-2 text-sm text-foreground'
const tools: Record<string, string> = {
  web: '网页检索', vision: '识图', image_gen: '生成图片', memory: '记忆', session_search: '会话搜索',
  todo: '待办', clarify: '追问'
}

// A passive notice only. The normal platform card takes over after the
// paired adapter appears in the backend's platform list.
export function needsWechatNativeSetup(platforms: readonly { id: string }[] | null, scope: ProfileScope) {
  const profile = typeof scope === 'object' ? scope?.profile ?? 'default' : scope
  return profile === 'default' && platforms !== null && !platforms.some(platform => platform.id === plugin)
}

export function WechatNativeSetup({ className }: { className?: string }) {
  const guide = 'https://github.com/jinshenganyuci/Docker-Hermes/blob/main/extensions/wechat-native/README.md'
  return (
    <details className={cn('min-w-0 rounded-xl border border-border bg-background text-sm text-foreground', className)}>
      <summary className="cursor-pointer rounded-xl px-4 py-3 focus-visible:outline-2 focus-visible:outline-primary">
        <span className="ml-1 inline-flex flex-wrap items-center gap-2 align-middle">
          <SiWechat aria-hidden className="size-4 text-[#07c160]" />
          <span className="font-semibold">WeChat Native</span>
          <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            <StatusDot tone="muted" /> 未连接 · 首次设置
          </span>
        </span>
      </summary>
      <div className="grid gap-2 border-t border-border px-4 py-3 text-xs leading-relaxed text-muted-foreground">
        <p>以下步骤适用于 Docker-Hermes 内置版。微信默认关闭，需要先在手机端完成配对。</p>
        <ol className="grid list-decimal gap-2 pl-4">
          <li>在 <code className="break-all">./data/wechat-native-private/</code> 下准备 <code>device/</code> 和 <code>state/</code>。
            把配对签发的 <code>binding.json</code>、<code>ca.pem</code>、<code>client.pem</code> 和 <code>client.key</code>
            放入 <code>device/</code>。主动发送和例行任务投递还需要手机端独立签发的 <code>delivery.key</code>。</li>
          <li>在 <code>./data/.env</code> 加入 <code>WN_ENABLED=1</code> 和 <code className="break-all">WN_ENDPOINT=https://手机地址</code>。
            地址须匹配手机端证书，密钥只放在设备目录。</li>
          <li>在 <code>./data/config.yaml</code> 合并下列配置，保留原有配置。
            <pre className="mt-1 overflow-x-auto rounded-md bg-muted p-2 font-mono text-foreground">
              {`plugins:
  enabled:
    - wechat_native
platforms:
  wechat_native:
    enabled: true
gateway:
  multiplex_profiles: true`}
            </pre>
          </li>
        </ol>
        <p>配对目录和文件应归容器用户所有，目录权限为 <code>0700</code>，私钥权限为 <code>0600</code>。</p>
        <p>运行 <code>docker compose restart hermes</code>，再刷新页面并在管理中绑定管理员。</p>
        <a className="w-fit text-primary underline underline-offset-2" href={guide} rel="noopener noreferrer" target="_blank">
          查看配对、权限和外挂部署说明
        </a>
      </div>
    </details>
  )
}

function PolicyHelp() {
  return (
    <details className={caption}>
      <summary className="cursor-pointer font-medium text-foreground">好友可以用哪些工具？</summary>
      <p className="mt-1.5">可选{Object.values(tools).join('、')}。</p>
      <p className="mt-1">手动创建时，请在 Hermes「智能体」中新建独立档案，至少勾选一项上述工具。全选或全部取消会恢复默认工具集。请关闭外部插件、钩子和其他连接。</p>
      <p className="mt-1">使用主智能体的模型账户时，将提供方和模型设为继承启动智能体，再勾选「与主智能体共享密钥和账户」。每位好友的会话和记忆独立。</p>
      <p className="mt-1">禁止终端、文件工具、代码执行、电脑控制、定时任务、连接管理、任务委派和浏览器操作。</p>
      <p className="mt-1">如需知识库等 MCP 服务，请先在该智能体中配置远程服务，使用专属凭据，再回到这里逐项放行。未放行或配置发生变化时，该智能体会暂停微信访问。</p>
    </details>
  )
}

function ProfilePermissions({ agent, onReady, onSaving }: {
  agent: string
  onReady: (ready: boolean) => void
  onSaving: (saving: boolean) => void
}) {
  const [info, setInfo] = useState<Permissions>()
  const [confirm, setConfirm] = useState<Server>()
  const [error, setError] = useState('')
  const [pending, setPending] = useState(true)
  const sequence = useRef(0)
  const writing = useRef(false)

  const check = useCallback(async (server?: Server) => {
    if (writing.current) return
    const current = ++sequence.current
    if (server) {
      writing.current = true
      onSaving(true)
    }
    onReady(false)
    setError('')
    setPending(true)
    setConfirm(undefined)
    try {
      const next = server
        ? await pluginRest<Permissions>(plugin, '/permissions/mcp', {
            method: 'POST', body: { agent, server: server.name, fingerprint: server.fingerprint, approved: !server.approved }
          })
        : await pluginRest<Permissions>(plugin, '/permissions?agent=' + encodeURIComponent(agent))
      if (sequence.current !== current) return
      if (!Array.isArray(next.mcp) || !Array.isArray(next.tools)) throw new Error()
      setInfo(next)
      onReady(next.ready === true)
    } catch {
      if (sequence.current !== current) return
      // Never retry a decision after a timeout or display the previous fingerprint as current.
      setInfo(undefined)
      setError(server ? '未确认操作结果，请重新检查服务配置与放行状态。' : '检查失败，请核对智能体是否仍存在并属于当前账号。')
    } finally {
      if (sequence.current === current) {
        setPending(false)
        if (server) {
          writing.current = false
          onSaving(false)
        }
      }
    }
  }, [agent, onReady, onSaving])

  useEffect(() => {
    void check()
    return () => { sequence.current++ }
  }, [check])

  return (
    <div className="grid min-w-0 gap-2 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span aria-live="polite" className={info?.ready && !pending ? 'text-emerald-700 dark:text-emerald-400' : 'text-muted-foreground'}>
          {pending ? '正在核对权限…' : info?.ready ? '已通过权限检查' : '权限检查未通过'}
        </span>
        <Button disabled={pending} onClick={() => void check()} size="xs" type="button" variant="ghost">
          <RefreshCw aria-hidden /> 重新检查
        </Button>
      </div>
      {error && <p className="text-destructive" role="alert">{error}</p>}
      {info && (
        <>
          {!info.ready && info.message && <p className="break-words leading-5 text-destructive">{info.message}</p>}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-muted-foreground">内置工具</span>
            {info.tools.length === 0 && <span>未选择</span>}
            {info.tools.map(tool => (
              <span className="rounded-md border border-border bg-background px-2 py-1" key={tool} title={tool}>
                {tools[tool] || tool}
              </span>
            ))}
          </div>
          <p className={caption}>MCP 服务 · {info.mcp.length ? '已放行 ' + info.mcp.filter(s => s.approved).length + ' / ' + info.mcp.length : '未配置'}</p>
          {info.mcp.length > 0 && (
            <div className="min-w-0 divide-y divide-border rounded-lg bg-background px-2.5">
              {info.mcp.map(server => (
                <div className="min-w-0 py-2" key={server.name}>
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <div className="min-w-0 flex-1 basis-32 break-all leading-5">
                      <bdi className="font-medium">{server.name}</bdi>
                      <span className="ml-2 text-muted-foreground">{server.approved ? '已放行' : server.eligible ? '待放行' : '不可放行'}</span>
                      {server.host && <bdi className="block text-muted-foreground" dir="ltr">{server.host}</bdi>}
                    </div>
                    {(server.eligible || server.approved) && confirm !== server && (
                      <Button aria-label={(server.approved ? '撤销放行 ' : '放行 ') + server.name}
                        disabled={pending} onClick={() => setConfirm(server)} size="sm" type="button" variant="outline">
                        {server.approved ? '撤销放行' : '放行'}
                      </Button>
                    )}
                  </div>
                  {confirm === server && (
                    <div className="mt-2 grid gap-2 leading-5">
                      <p className="break-all text-muted-foreground">配置指纹 <code>{server.fingerprint.slice(0, 16)}</code></p>
                      <p>{server.approved ? '撤销后，请在智能体中移除该服务或重新放行，才能继续微信访问。' :
                        '该智能体将能调用服务提供的工具。请先在 Hermes 核对服务地址和可访问的数据，确认适合此好友。'}</p>
                      <div className="flex flex-wrap justify-end gap-2">
                        <Button onClick={() => setConfirm(undefined)} size="sm" type="button" variant="ghost">取消操作</Button>
                        <Button onClick={() => void check(server)} size="sm" type="button" variant={server.approved ? 'destructive' : 'default'}>
                          {server.approved ? '确认撤销放行' : '确认放行'}
                        </Button>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
          <p className={caption}>MCP 放行独立保存，从后续请求生效。修改服务配置后需重新放行。</p>
        </>
      )}
      <PolicyHelp />
    </div>
  )
}

function Identity({ friend }: { friend: Friend }) {
  const name = [friend.remark, friend.nickname].filter((s, i, a) => s && a.indexOf(s) === i).join(' · ')
  return (
    <div className="min-w-0 flex-1 basis-36">
      {name && <div className="truncate text-sm font-medium"><bdi>{name}</bdi></div>}
      <bdi className="block select-text break-all font-mono text-xs text-muted-foreground" dir="ltr">{friend.wxid}</bdi>
    </div>
  )
}

// pluginRest follows the focused chat. Do not show or edit another profile's
// grants when the settings owner differs from the request's actual owner.
export default function WechatNative() {
  const settings = useStore($settingsScopeProfile)
  const pinned = useSettingsOwner()
  const focused = useStore($focusedAgentOwner)
  const ambient = useStore($apiRequestScope)
  const connection = pinned?.connectionId || ambient.connectionId || 'local'
  const actual = focused?.connectionId || ambient.connectionId || 'local'
  if ((pinned?.profile || settings) !== 'default' || (focused?.profile || ambient.profile || 'default') !== 'default' ||
      connection !== actual) {
    return <p className="mt-4 text-xs text-muted-foreground">请在同一连接的主智能体下管理微信好友。</p>
  }
  return <Manager key={connection} />
}

function Manager() {
  const [state, setState] = useState<Snapshot>()
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<Friend[]>()
  const [edit, setEdit] = useState<Edit>()
  const [inspecting, setInspecting] = useState<string>()
  const [mcpSaving, setMcpSaving] = useState(false)
  const [ready, setReady] = useState(false)
  const [busy, setBusy] = useState<'loading' | 'saving' | 'searching'>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const generation = useRef(0)
  const saving = useRef(false)

  const refresh = useCallback(async (notice = '') => {
    const current = ++generation.current
    setBusy('loading')
    setError('')
    setNotice(notice)
    setEdit(undefined)
    setInspecting(undefined)
    setQuery('')
    setResults(undefined)
    try {
      const snapshot = await pluginRest<Snapshot>(plugin, '/state')
      if (current !== generation.current) return
      if (!Array.isArray(snapshot.bindings) || !Array.isArray(snapshot.profiles)) throw new Error()
      setState(snapshot)
    } catch {
      if (current === generation.current) {
        setState(undefined)
        setError('暂时无法读取授权列表，请检查扩展是否已启用、设备是否已完成配对。')
      }
    } finally {
      if (current === generation.current) setBusy(undefined)
    }
  }, [])

  useEffect(() => {
    void refresh()
    return () => { generation.current++ }
  }, [refresh])

  async function search() {
    const q = query.trim()
    if (busy || edit || !q || !state?.online) return
    const current = ++generation.current
    setBusy('searching')
    setResults(undefined)
    setNotice('')
    setError('')
    try {
      const { items } = await pluginRest<{ items: Contact[] }>(plugin, '/contacts', { method: 'POST', body: { q } })
      if (current !== generation.current) return
      setResults(items.filter(c => c.is_friend && c.target.type === 'contact' && c.target.id)
        .map(c => ({ wxid: c.target.id, nickname: c.nickname, remark: c.remark })))
    } catch {
      if (current === generation.current) setError('通讯录查询失败，请确认分身在线。')
    } finally {
      if (current === generation.current) setBusy(undefined)
    }
  }

  function begin(friend: Friend, kind: Edit['kind'], previous?: string) {
    setError('')
    setNotice('')
    setReady(false)
    setEdit({ friend, kind, previous, profile: previous || '' })
  }

  async function save() {
    if (!edit || !state || busy || saving.current || mcpSaving || (edit.kind === 'bind' && edit.profile && !ready)) return
    saving.current = true
    const current = ++generation.current
    const { friend, kind, profile } = edit
    const body = kind === 'bind' ? { wxid: friend.wxid, profile } : { wxid: friend.wxid }
    setBusy('saving')
    setError('')
    try {
      await pluginRest(plugin, '/' + kind, { method: 'POST', body, timeoutMs: 30000 })
      if (current !== generation.current) return
      await refresh({ revoke: '已撤销该好友的访问权限。', bind: '已保存好友与智能体的绑定。', owner: '管理员已设置。' }[kind])
    } catch {
      if (current === generation.current) {
        // A timeout can follow a committed change. Reload before any further action.
        await refresh()
        setError('操作结果未确认，请核对授权列表和智能体占用情况。')
      }
    } finally {
      saving.current = false
    }
  }

  const bound = new Set(state?.bindings.map(b => b.wxid))
  const reserved = new Set(['default', state?.profile, ...(state?.bindings ?? [])
    .filter(b => b.wxid !== edit?.friend.wxid).map(b => b.profile)])
  const profiles = state?.profiles.filter(p => {
    if (!p || reserved.has(p)) return false
    return !state.available || state.available.includes(p) || edit?.previous === p ||
      (edit?.kind === 'bind' && state.reserved?.[p] === edit.friend.wxid)
  }) ?? []
  const candidates = state?.profiles.filter(p => p !== 'default' && p !== state.profile && (
    state.available?.includes(p) || state.bindings.some(b => b.profile === p) || Object.hasOwn(state.reserved ?? {}, p)
  )) ?? []
  const subject = state?.bindings.find(b => b.profile === inspecting)
  const applying = busy === 'saving'
  const cannotSave = Boolean(busy || mcpSaving || (edit && edit.kind !== 'revoke' && !state?.online)
    || (edit?.kind === 'bind' && (edit.profile === edit.previous
      || (edit.profile && (!profiles.includes(edit.profile) || !ready)))))

  return (
    <section aria-label="微信好友授权" className="mt-5 min-w-0 rounded-xl border border-border bg-background p-4 text-sm text-foreground">
      <div className="flex flex-wrap items-center gap-2">
        <ShieldCheck aria-hidden className="size-4 text-primary" />
        <h4 className="mr-auto font-semibold">好友授权</h4>
        {state && (
          <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            <span className={state.online ? 'size-2 rounded-full bg-emerald-500' : 'size-2 rounded-full bg-muted-foreground'} />
            {state.online ? '分身在线' : '分身离线'}
          </span>
        )}
        <Button aria-label="刷新授权列表" disabled={Boolean(busy || edit || mcpSaving)} onClick={() => void refresh()} size="icon-xs" type="button" variant="ghost">
          <RefreshCw aria-hidden className={busy === 'loading' ? 'animate-spin' : undefined} />
        </Button>
      </div>
      <div aria-live="polite" className={caption}>
        {!state && busy && <p className="mt-3">正在读取授权列表…</p>}
        {error && <p className="mt-3 text-destructive" role="alert">{error}</p>}
        {notice && <p className="mt-3 text-primary">{notice}</p>}
      </div>
      {state && (
        <>
          {state.sync_pending && <p role="status" className="mt-2 text-xs text-destructive">手机授权名单正在同步</p>}
          <p className={'mt-2 ' + caption}>
            {!state.admin ? '首次使用，请搜索并核对你本人的微信，设为唯一管理员。' :
              state.owner_dm_only ? '当前仅回复管理员私聊。' :
                '已授权好友可私聊，也可在共同群聊中 @ 机器人。'}
          </p>
          {state.admin && (
            <div className={row}>
              <Identity friend={{ wxid: state.admin, remark: '管理员' }} />
              <bdi className="break-all font-medium text-primary">{state.profile}</bdi>
            </div>
          )}
          {inspecting !== undefined ? (
            <div className="mt-3 grid min-w-0 gap-3 rounded-lg bg-muted/50 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h5 className="font-medium">工具与 MCP</h5>
                <Button disabled={mcpSaving} onClick={() => setInspecting(undefined)} size="sm" type="button" variant="ghost">返回好友列表</Button>
              </div>
              {candidates.length > 0 ? (
                <>
                  <select aria-label="检查好友智能体权限" className={selectClass} disabled={mcpSaving}
                    onChange={e => setInspecting(e.currentTarget.value)} value={inspecting}>
                    {candidates.map(p => <option key={p} value={p}>{p}</option>)}
                  </select>
                  {subject ? <Identity friend={subject} /> : (
                    <p className={caption}>这个智能体尚未绑定。可以先放行 MCP 服务，再单独授权好友。</p>
                  )}
                  <ProfilePermissions agent={inspecting} key={inspecting} onReady={setReady} onSaving={setMcpSaving} />
                </>
              ) : (
                <>
                  <p className={caption}>暂无好友智能体。请在 Hermes 中创建，或授权好友时选择自动创建。</p>
                  <PolicyHelp />
                </>
              )}
            </div>
          ) : !edit ? (
            <>
              <div className="mt-3 flex min-w-0 items-center gap-2">
                <Input
                  aria-label="搜索微信好友"
                  className="min-w-0 flex-1"
                  disabled={Boolean(busy) || !state.online}
                  maxLength={128}
                  onChange={e => { setQuery(e.currentTarget.value); setResults(undefined) }}
                  onKeyDown={e => {
                    if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
                      e.preventDefault()
                      void search()
                    }
                  }}
                  placeholder="备注、昵称或 wxid"
                  type="search"
                  value={query}
                />
                <Button disabled={Boolean(busy) || !query.trim() || !state.online}
                  loading={busy === 'searching'} onClick={() => void search()} size="sm" type="button" variant="secondary">
                  <Search aria-hidden /> 搜索
                </Button>
              </div>
              {!state.online && <p className={'mt-2 ' + caption}>分身离线，暂时无法搜索好友或新增授权。</p>}
              {results && (
                <div className="mt-2 max-h-64 divide-y divide-border overflow-auto rounded-lg bg-muted/40 px-3">
                  {!results.length && <p className={'py-3 ' + caption}>未找到好友，试试完整的 wxid。</p>}
                  {results.map(friend => (
                    <div className={row} key={friend.wxid}>
                      <Identity friend={friend} />
                      {friend.wxid === state.admin || bound.has(friend.wxid) ? (
                        <span className={caption}>{friend.wxid === state.admin ? '管理员' : '已授权'}</span>
                      ) : (
                        <Button disabled={Boolean(busy)} onClick={() => begin(friend, state.admin ? 'bind' : 'owner')}
                          size="sm" type="button">{state.admin ? '授权' : '设为管理员'}</Button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </>
          ) : (
            <div className="mt-3 grid min-w-0 gap-3 rounded-lg bg-muted/50 p-3">
              <div className="min-w-0"><Identity friend={edit.friend} /></div>
              {edit.kind === 'revoke' ? (
                <p className={caption}>撤销后，该好友的私聊和群聊 @ 将不再触发回复。</p>
              ) : edit.kind === 'owner' ? (
                <p className={caption}>管理员固定绑定主智能体 <code>default</code>。请核对微信号，确认后此绑定将锁定。</p>
              ) : (
                <>
                  <label className="grid min-w-0 gap-1.5 text-xs font-medium">
                    好友专属智能体
                    <select className={selectClass} disabled={Boolean(busy || mcpSaving)}
                      onChange={e => { setReady(false); setEdit({ ...edit, profile: e.currentTarget.value }) }} value={edit.profile}>
                      <option value="">自动创建独立智能体</option>
                      {profiles.map(p => <option key={p} value={p}>{p}</option>)}
                    </select>
                  </label>
                  <p className={caption}>
                    {edit.profile ? '请选择该好友专用的智能体，绑定前请核对已有记忆和工具权限。' :
                      '新智能体继承启动智能体的模型和速度，通过 Hermes 原生设置共享主智能体的模型账户。会话和记忆独立，初始不启用工具。'}
                  </p>
                  {edit.profile ? (
                    <ProfilePermissions agent={edit.profile} key={edit.profile} onReady={setReady} onSaving={setMcpSaving} />
                  ) : <PolicyHelp />}
                </>
              )}
              <div className="flex flex-wrap justify-end gap-2">
                <Button disabled={applying || mcpSaving} onClick={() => setEdit(undefined)} size="sm" type="button" variant="ghost">取消</Button>
                <Button disabled={cannotSave}
                  loading={applying} onClick={() => void save()} size="sm" type="button"
                  variant={edit.kind === 'revoke' ? 'destructive' : 'default'}>
                  {edit.kind === 'owner' ? '确认设为管理员' : edit.kind === 'revoke' ? '确认撤销' : edit.previous ? '确认改绑' : '确认授权'}
                </Button>
              </div>
            </div>
          )}
          {state.admin && inspecting === undefined && (
            <div className="mt-4 border-t border-border pt-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h5 className="text-xs font-medium text-muted-foreground">已授权好友 · {state.bindings.length}</h5>
                <Button disabled={Boolean(edit || busy)} onClick={() => setInspecting(candidates[0] || '')}
                  size="sm" type="button" variant="outline">工具与 MCP</Button>
              </div>
              <p className={'mt-2 ' + caption}>每位好友的会话和记忆相互独立。请在对应智能体中设置模型、速度和内置工具，在这里放行 MCP 服务。</p>
              {!state.bindings.length && <p className={'mt-2 ' + caption}>尚未授权好友。搜索通讯录即可添加。</p>}
              <div className="max-h-80 divide-y divide-border overflow-auto">
                {state.bindings.map(binding => (
                  <div className={row} key={binding.wxid}>
                    <Identity friend={binding} />
                    <bdi className="break-all text-xs font-medium text-primary">{binding.profile}</bdi>
                    <div className="flex flex-wrap gap-1">
                      <Button disabled={Boolean(edit || busy) || !candidates.includes(binding.profile)} onClick={() => setInspecting(binding.profile)}
                        size="sm" type="button" variant="ghost">权限</Button>
                      <Button disabled={Boolean(edit || busy) || !state.online} onClick={() => begin(binding, 'bind', binding.profile)}
                        size="sm" type="button" variant="secondary">改绑</Button>
                      <Button disabled={Boolean(edit || busy)} onClick={() => begin(binding, 'revoke', binding.profile)}
                        size="sm" type="button" variant="ghost">撤销</Button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  )
}

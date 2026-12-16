import os,sys,tempfile,logging,pathlib,json,uuid,socket
def offline(event,args):
    if event in {"socket.connect","socket.getaddrinfo","socket.sendto"}:
        raise RuntimeError('No network access in the test')
sys.addaudithook(offline)
home=tempfile.TemporaryDirectory(prefix="hermes-tier-check-",dir="/dev/shm" if os.getenv("TEST_IN_RAM")=="1" else None)
assert __debug__, "Do not run self-checks with python -O"

host="test-"+uuid.uuid4().hex[:12]+".invalid"
base="https://"+host+"/v1"


models=["gpt-6.2-sol","synthetic-provider-alt","gpt-5.6-luna","noncatalog-alias-xyz","vendor/new-custom-test","claude-opus-4-8","gpt-5-codex","grok-4.6","qwen-unknown"]
key="offline-probe-"+uuid.uuid4().hex
os.environ.update(HOME=home.name,HERMES_HOME=home.name,OPENAI_BASE_URL=base,OPENAI_API_KEY=key,RELAY_TEST_KEY=key,NO_PROXY="*",HERMES_NO_TELEMETRY="1")
logging.disable(logging.CRITICAL)
sys.path.insert(0,"/opt/hermes")
os.chdir(home.name)
profile={"model":{"default":models[3],"provider":"openai-api","base_url":base,"api_mode":"codex_responses"},
"providers":{"custom-name":{"name":"Private relay","model":models[3],"api_mode":"codex_responses","models":{x:{} for x in models},"discover_models":False,"base_url":base,"key_env":"RELAY_TEST_KEY"}}}
pathlib.Path("config.yaml").write_text(json.dumps(profile))
import httpx,openai
from hermes_cli.inventory import _apply_capabilities,build_models_payload,load_picker_context
from hermes_cli.models import resolve_fast_mode_overrides as over, _openai_discovery_base_url
from hermes_cli.runtime_provider import resolve_runtime_provider
from agent.transports.codex import ResponsesApiTransport
from agent.transports.chat_completions import ChatCompletionsTransport
from gateway.run_turn_prepare import GatewayTurnPrepareMixin
from agent.fast_mode import parse_service_tier
from gateway.session_local import effort_fields
from types import SimpleNamespace

import hashlib
from agent.codex_service_tiers import ultrafast_offered
from gateway.session_worker_construct import routing_agent_kwargs
from hermes_cli.models import model_supports_fast_mode
from agent.fast_mode import effective_request_overrides
from unittest.mock import patch
from gateway.session_tui_config import service_tier_options
msg=[dict(role="user",content="offline check")]
assert _openai_discovery_base_url("openai-api")==base
probe="vendor/alias-"+uuid.uuid4().hex
routes=[("openai-api",None),("openai-api",base),("openai-api","https://api.openai.com/v1"),
        ("custom:alias","https://another.invalid:9443/path/v2"),("custom","http://127.0.0.1:8800/api"),
        ("sub2api","https://third.invalid/"),("xai","https://api.x.ai/v1"),
        ("openai-codex","https://chatgpt.com/backend-api/codex"),("bedrock",None),
        ("anthropic","https://api.anthropic.com"),("moa",None)]
rows=[dict(slug=p,api_url=url,models=models+[probe]) for p,url in routes]
_apply_capabilities(rows,metadata_config=profile)
for row in rows:
 for model in row["models"]:
    c=row["capabilities"][model]
    assert c.get("fast") and c.get("ultrafast"), (row["slug"],model,c)
    p,url=row["slug"],row["api_url"]
    assert ultrafast_offered(model,provider=p,base_url=url)
    for word in ("normal","off","","unexpected"):
        assert over(model,provider=p,base_url=url,tier=word) is None
    assert over(model,provider=p,base_url=url,tier="fast")==({"speed":"fast"} if p=="anthropic" else {"service_tier":"priority"})
    assert over(model,provider=p,base_url=url,tier="ultrafast")=={"service_tier":"ultrafast"}
    ns=SimpleNamespace(model=model,provider=p,base_url=url,api_key=key)
    conn=SimpleNamespace(authority=SimpleNamespace(profile_id=home.name,agent=lambda ref:ns))
    assert {'normal','fast','ultrafast'}<=set(service_tier_options(conn,None,None))
    if p in ("xai","openai-codex","custom","openai-api","custom:alias"):
        ns.api_mode="codex_responses"
        for choice in ("ultrafast","priority"):
            ns.service_tier=choice
            ns.request_overrides=over(model,provider=p,base_url=url,tier=choice)
            with patch("agent.codex_service_tiers._tiers_for_model",return_value=frozenset()):
                overrides=effective_request_overrides(ns)
            args=ResponsesApiTransport().build_kwargs(model,msg,provider=p,provider_name=p,base_url=url,request_overrides=overrides)
            assert args.get("service_tier")==choice,(p,model,choice)
assert over("",tier="fast") is None
print("PASS picker + session choices",len(routes),"routes x",len(models)+1,"model names, including random alias")
sent=[]
def capture(req):
 body=json.loads(req.content)
 assert req.url.host==host and req.url.scheme=="https"
 assert 'speed' not in body
 sent.append((req.url.path,body['model'],body.get('service_tier','omitted')))
 if req.url.path.endswith('/responses'):
    payload={'object':'response','id':'resp_test','output':[],'status':'completed'}
 else:
    payload={'object':'chat.completion','id':'chatcmpl_test','model':body['model'],'choices':[],'created':1}
 return httpx.Response(200,json=payload)
opts=[('normal','omitted'),('fast','priority'),('ultrafast','ultrafast'),('normal','omitted')]
with openai.OpenAI(api_key=key,base_url=base,http_client=httpx.Client(transport=httpx.MockTransport(capture))) as client:
 for reqp in ['openai-api','custom:custom-name','custom-name']:
  for model in models:
   rt=resolve_runtime_provider(requested=reqp,target_model=model)
   p=rt['provider']
   assert rt['base_url'].rstrip('/')==base and rt['api_key']==key and rt['api_mode']=='codex_responses'
   assert model_supports_fast_mode(model,provider=p,base_url=base)
   assert ultrafast_offered(model,provider=p,base_url=base)
   ns=SimpleNamespace(model=model,provider=p,base_url=base,api_key=key)
   conn=SimpleNamespace(authority=SimpleNamespace(profile_id=home.name,agent=lambda ref:ns))
   choices=service_tier_options(conn,None,None)
   assert {'normal','fast','ultrafast'}<=set(choices),choices
   for mode,sender,transport,url in [('codex_responses',client.responses.create,ResponsesApiTransport(),'/v1/responses'),
                                      ('chat_completions',client.chat.completions.create,ChatCompletionsTransport(),'/v1/chat/completions')]:
    for word,expected in opts:
     tier=parse_service_tier(word)
     a=GatewayTurnPrepareMixin._resolve_turn_agent_config(None,'offline',model,{**rt,"api_mode":mode},tier=tier)
     w=routing_agent_kwargs({'agent': {'service_tier':word}},model,p,base)
     assert (w['request_overrides'] or {})==(a['request_overrides'] or {})
     ns.api_mode=mode
     ns.service_tier=a['service_tier']
     ns.request_overrides=a["request_overrides"]
     overrides=effective_request_overrides(ns)
     assert effort_fields(None,tier,model,p,base,mode)["fast"]==(word!="normal")
     args=transport.build_kwargs(model,msg,provider=p,provider_name=p,base_url=base,request_overrides=overrides)
     sender(**args)
     assert sent[-1]==(url,model,expected),(p,model,word,sent[-1])
  print('PASS',reqp, '->',p,'; Normal -> Fast -> Ultrafast -> Normal on Responses and Chat')
print("PASS mock HTTP",len(sent),"requests,",len(models),"models")
payload=build_models_payload(load_picker_context(),capabilities=True,probe_custom_providers=False,for_picker=True,non_blocking_catalogs=True)
for slug in ('openai-api','custom-name'):
 row=next(r for r in payload['providers'] if r['slug']==slug)
 assert row['capabilities'][models[3]]['ultrafast'] and row['capabilities'][models[3]]['fast']
 print("PASS inventory",slug,models[3],len(row['models']))
assert len(sent)==216
print("PASS no network or credentials required")
os.chdir("/opt/hermes")
home.cleanup()
print("VERIFIED")

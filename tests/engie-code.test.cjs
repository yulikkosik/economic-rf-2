const test = require('node:test')
const assert = require('node:assert/strict')
const {readFileSync} = require('node:fs')
const {route, limits} = require('../.github/scripts/engie-code.cjs')

function fixture(open = false) {
  const user = {login:'yulikkosik',id:368142780,type:'User'}
  const repository = {full_name:'yulikkosik/economic-rf-2',owner:user,id:1493642304,default_branch:'main'}
  const body = '[ENGIE-CODE] Тест'
  const issue = {user,id:90,number:9,body:open ? body : 'Опис',title:'Проба',
    state:'open',locked:false,author_association:'OWNER',updated_at:'2026-12-01T00:00:00Z',
    url:'https://api.github.com/repos/yulikkosik/economic-rf-2/issues/9'}
  const comment = {id:91,body,user,author_association:'OWNER',issue_url:issue.url,updated_at:issue.updated_at}
  const payload = {sender:user,repository,issue,comment,action:open?'opened':'created'}
  const context = {actor:user.login,ref:'refs/heads/main',payload,eventName:open?'issues':'issue_comment'}
  const live = structuredClone(payload)
  const history = []
  const github = {rest:{issues:{
    get:async()=>({data:live.issue}),getComment:async()=>({data:live.comment})
  },actions:{listArtifactsForRepo:()=>{}}},paginate:{iterator:async function*(){
    yield {data:[{name:'інший-звіт'}]}
    yield {data:history}
  }}}
  const args = {context,github,mode:'simulate',triggeringActor:user.login,now:new Date('2026-12-12T00:00Z')}
  return {args,payload,live,history, run:()=>route(args)}
}

for (const open of [true,false]) test(open?'Нове завдання':'Новий коментар',async()=>{
  const f=fixture(open)
  const first=await f.run()
  assert.equal(first.status,'імітація')
  f.history.push({name:first.name})
  assert.equal((await f.run()).status,'повтор')
  if (!open) {
    f.payload.comment.id = f.live.comment.id = 92
    assert.equal((await f.run()).status,'повтор')
  }
})
for (const [name,edit] of Object.entries({
  'змінна відсутня':f=>delete f.args.mode,
  'платний режим відсутній':f=>f.args.mode='live',
  'інший автор':f=>f.payload.comment.user={...f.payload.sender,id:1},
  'бот':f=>f.payload.sender={...f.payload.sender,type:'Bot'},
  'чужа роль':f=>f.payload.comment.author_association='MEMBER',
  'змінено ініціатора':f=>f.args.triggeringActor='guest',
  'інший репозиторій':f=>f.payload.repository.id++,
  'інша гілка':f=>f.args.context.ref='refs/heads/example',
  'редагування':f=>f.payload.action='edited',
  'запит на злиття':f=>f.payload.issue.pull_request={},
  'закрите завдання':f=>f.live.issue.state='closed',
  'заблоковане завдання':f=>f.live.issue.locked=true,
  'підміна після створення':f=>f.live.comment.body+=' інший текст',
  'інше завдання':f=>f.live.comment.issue_url+='1',
  'без маркера':f=>f.live.comment.body=f.payload.comment.body='Опис',
  'старий канал':f=>f.live.comment.body=f.payload.comment.body='[ENGIE-TASK] Проба',
  'обидва маркери':f=>f.live.comment.body=f.payload.comment.body='[ENGIE-CODE] [ENGIE-TASK]',
  'відсутній текст':f=>f.live.comment.body=f.payload.comment.body='[ENGIE-CODE] ',
  'завеликий текст':f=>f.live.comment.body=f.payload.comment.body='[ENGIE-CODE] '+'я'.repeat(4000)
})) test('Пропуск — '+name, async()=>{
  const f=fixture()
  edit(f)
  assert.deepEqual(await f.run(),{status:'відхилено'})
})
test('Довільний текст лишається даними поза звітом',async()=>{
  const f=fixture()
  f.live.comment.body=f.payload.comment.body='[ENGIE-CODE] НЕ_КОПІЮВАТИ; throw Error()'
  const result=await f.run()
  assert.equal(result.status,'імітація')
  assert.doesNotMatch(JSON.stringify(result),/НЕ_КОПІЮВАТИ/)
})
test('Два дозволи за добу, десять за місяць, межа UTC',async()=>{
  const f=fixture()
  assert.deepEqual(limits,{run:50,day:100,month:500})
  for (let i=0;i<10;i++) {
    f.args.now=new Date(Date.UTC(2026,11,1+Math.floor(i/2)))
    f.live.comment.id=f.payload.comment.id=100+i
    f.live.comment.body=f.payload.comment.body='[ENGIE-CODE] '+i
    const result=await f.run()
    assert.equal(result.status,'імітація')
    f.history.push({name:result.name})
    f.live.comment.id=f.payload.comment.id=200+i
    f.live.comment.body=f.payload.comment.body+=' тест'
    if (i%2) assert.equal((await f.run()).status,'ліміт')
  }
  f.args.now=new Date('2026-12-31T23:59Z')
  assert.equal((await f.run()).status,'ліміт')
  f.args.now=new Date('2027-01-01T00:00Z')
  assert.equal((await f.run()).status,'імітація')
})
test('За помилки журналу не видавати дозволу',async()=>{
  const f=fixture()
  f.history.push({name:'engie-sim-?'})
  await assert.rejects(f.run(),/журнал/)
  f.args.github.paginate.iterator=async function*(){throw Error('403')}
  await assert.rejects(f.run(),/403/)
})
test('Відсутні платні кроки, секрети, командна оболонка та запис у Git',()=>{
  const yaml=readFileSync('.github/workflows/engie-code.yml','utf8')
  const code=readFileSync('.github/scripts/engie-code.cjs','utf8')
  assert.match(yaml,/vars\.ENGIE_CODE_MODE == 'simulate'/)
  assert.doesNotMatch(yaml+code,/secrets\.|openai-api-key|openai\/codex-action|:\s*write\b|child_process|^\s*(- )?run:|\beval\(/im)
  assert.doesNotMatch(yaml,/\$\{\{[^}]*\.(body|title)/)
})

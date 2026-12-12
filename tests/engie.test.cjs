const test = require('node:test')
const assert = require('node:assert/strict')
const {readFileSync} = require('node:fs')
const yaml = readFileSync('.github/workflows/engie-trial.yml', 'utf8')
// Тестуємо статичний блок із файлу процесу. Текст події передаємо тільки в context.
const source = yaml.split('          script: |\n')[1].replace(/^            /gm, '')
const execute = new (async () => {}).constructor('context', 'github', 'core', 'require', source)
const user = {id:368142780,login:'yulikkosik',type:'User'}
const bot = {login:'github-actions[bot]',type:'Bot'}
function fixture() {
  const issue = {user, id:12, number:7, url:'https://api.github.com/repos/yulikkosik/economic-rf-2/issues/7',
    title:'Проба', body:'Опис', author_association:'OWNER', state:'open'}
  const comment = {user, id:19, author_association:'OWNER', issue_url:issue.url, body:'[ENGIE-TASK] Проба'}
  const payload = {issue,comment,action:'created',sender:user,
    repository:{id:1493642304,full_name:'yulikkosik/economic-rf-2',owner:user}}
  const context = {payload,eventName:'issue_comment',actor:user.login,runId:123}
  const sent = [], logs = []
  const issues = {
    get:async () => ({data:issue}), getComment:async () => ({data:comment}),
    listComments: () => {}, createComment:async args => sent.push({...args,user:bot})
  }
  const github = {rest:{issues},paginate:{iterator:async function*(){
    yield {data:[{user,body:'коментар'}]}
    yield {data:sent}
  }}}
  return {payload,context,sent,logs,issues,run:() => execute(context,github,{info:x=>logs.push(x)},require)}
}

test('Новий Issue з маркером у назві або описі',async()=>{
  for (const field of ['title','body']) {
    const f=fixture()
    f.context.eventName='issues'
    f.payload.action='opened'
    f.payload.issue[field]='[ENGIE-TASK] Перевірка'
    await f.run()
    assert.equal(f.sent.length,1)
  }
})
test('Одна відповідь у тому самому Issue без виконання вмісту',async()=>{
  const f=fixture()
  f.payload.comment.body='[ENGIE-TASK]\nНЕ_КОПІЮВАТИ; throw Error()'
  await f.run()
  assert.equal(f.sent.length,1)
  assert.equal(f.sent[0].issue_number,7)
  assert.equal(f.sent[0].repo,'economic-rf-2')
  assert.equal(f.sent[0].owner,user.login)
  assert.doesNotMatch(JSON.stringify([f.sent,f.logs]),/НЕ_КОПІЮВАТИ/)
  assert.match(f.sent[0].body,/actions\/runs\/123/)
})
test('Повтор доставки й однаковий коментар з іншим номером',async()=>{
  const f=fixture()
  await f.run()
  await f.run()
  f.payload.comment.id++
  await f.run()
  assert.equal(f.sent.length,1)
  f.payload.comment.body+=' 2'
  await f.run()
  assert.equal(f.sent.length,2)
})
for (const [name,change] of Object.entries({
  'чужий автор':p=>p.comment.user={...user,id:1},
  'інший відправник':p=>p.sender={...user,login:'guest'},
  'бот':p=>p.comment.user=bot,
  'немає маркера':p=>p.comment.body='Опис [ENGIE-TASK]',
  'помилковий маркер':p=>p.comment.body='[ENGIE-TASK]abc',
  'PR':p=>p.issue.pull_request={},
  'редагування':p=>p.action='edited',
  'чужий репозиторій':p=>p.repository.id++,
  'немає прав власника':p=>p.comment.author_association='MEMBER',
  'закрито':p=>p.issue.state='closed',
  'коментар іншого Issue':p=>p.comment.issue_url='other'
})) test('Відмова — '+name,async()=>{
  const f=fixture()
  change(f.payload)
  await f.run()
  assert.equal(f.sent.length,0)
})
test('Змінений текст і відмова API не дають відповіді',async()=>{
  const f=fixture()
  f.issues.getComment=async()=>({data:{...f.payload.comment,body:'Оновлено'}})
  await f.run()
  f.issues.get=async()=>{throw Error('403')}
  await assert.rejects(f.run(),/403/)
  assert.equal(f.sent.length,0)
})
test('Без ключів моделі, доступу до коду та підстановки тексту події у скрипт',()=>{
  assert.doesNotMatch(yaml,/secrets\.|OPENAI|checkout@|contents:|pull-requests:/i)
  assert.doesNotMatch(source,/\$\{\{/)
  assert.match(yaml,/issues: write/)
})

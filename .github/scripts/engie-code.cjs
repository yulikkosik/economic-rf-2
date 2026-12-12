'use strict'
// Лише імітація. Цей модуль не запускає модель і не виконує текст завдання.
const {createHash} = require('node:crypto')
const owner = 'yulikkosik', repo = 'economic-rf-2'
const repository = owner + '/' + repo
const account = u => u?.login === owner && u.id === 368142780 && u.type === 'User'
const id = n => Number.isSafeInteger(n) && n > 0
const digest = text => createHash('sha256').update(text).digest('hex')
const marker = /^\[ENGIE-CODE\]\s+\S/u
const limits = Object.freeze({run: 50, day: 100, month: 500}) // умовні центи
const receipt = /^engie-sim-(\d{4}-\d{2}-\d{2})-([a-f0-9]{64})-([a-f0-9]{64})$/

function plan(context, mode, triggeringActor) {
  const p = context.payload, issue = p.issue
  if (mode !== 'simulate' || context.actor !== owner || triggeringActor !== owner ||
      context.ref !== 'refs/heads/main' || p.repository?.default_branch !== 'main' ||
      p.repository.full_name !== repository || p.repository.id !== 1493642304 ||
      !account(p.repository.owner) || !account(p.sender) || !id(issue?.id) ||
      !id(issue.number) || issue.pull_request || issue.state !== 'open' || issue.locked) return
  const opening = context.eventName === 'issues' && p.action === 'opened'
  if (!opening && !(context.eventName === 'issue_comment' && p.action === 'created')) return
  const entry = opening ? issue : p.comment
  if (!account(entry?.user) || entry.author_association !== 'OWNER' || !id(entry.id)) return
  const body = entry.body
  if (typeof body !== 'string' || body.length > 4000 || !marker.test(body) ||
      body.includes('[ENGIE-TASK]') || (opening && issue.title?.includes('[ENGIE-TASK]'))) return
  const canonical = body.replace(/^\[ENGIE-CODE\]\s+/, '').trim().replaceAll('\r\n','\n')
  return {opening, event: digest(context.eventName + ':' + entry.id),
          task: digest(issue.id + ':' + canonical), number: issue.number}
}

function decide(request, history, today) {
  let day = 0, month = 0
  for (const name of history) {
    if (!name.startsWith('engie-sim-')) continue
    const row = receipt.exec(name)
    if (!row || row[1] > today) throw Error('Неповний або некоректний журнал імітацій')
    if (row[2] === request.event || row[3] === request.task) return {status:'повтор'}
    if (row[1] === today) day += limits.run
    if (row[1].slice(0,7) === today.slice(0,7)) month += limits.run
  }
  if (day + limits.run > limits.day || month + limits.run > limits.month)
    return {status:'ліміт'}
  return {status:'імітація', name:'engie-sim-' + today + '-' + request.event + '-' + request.task}
}

async function route({context, github, mode, triggeringActor, now = new Date()}) {
  const request = plan(context, mode, triggeringActor)
  const skip = {status:'відхилено'}
  if (!request) return skip
  const {issue, comment} = context.payload
  const {data:live} = await github.rest.issues.get({owner,repo,issue_number:request.number})
  if (live.id !== issue.id || live.number !== request.number || live.pull_request ||
      live.state !== 'open' || live.locked) return skip
  const entry = request.opening ? issue : comment
  const current = request.opening ? live : (await github.rest.issues.getComment({
    owner,repo,comment_id:comment.id
  })).data
  const url = 'https://api.github.com/repos/' + repository + '/issues/' + request.number
  if (current.id !== entry.id || current.body !== entry.body || live.url !== url ||
      !account(current.user) || current.author_association !== 'OWNER' ||
      current.updated_at !== entry.updated_at ||
      (request.opening ? current.title !== issue.title : current.issue_url !== url)) return skip
  const history = []
  let pages = 0
  for await (const {data} of github.paginate.iterator(github.rest.actions.listArtifactsForRepo,
        {owner,repo,per_page:100})) {
    if (++pages > 20 || !Array.isArray(data)) throw Error('Не вдалося перевірити історію')
    for (const artifact of data) if (!artifact.expired) history.push(artifact.name)
  }
  if (!pages) throw Error('Немає відповіді журналу')
  return {...decide(request, history, now.toISOString().slice(0,10)), number:request.number}
}
module.exports = {route, limits}

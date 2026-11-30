export class ApiError extends Error {
  constructor(messages, status) {
    super(messages.join('; '))
    this.messages = messages
    this.status = status
  }
}

async function request(method, path, body) {
  const isForm = body instanceof FormData
  const res = await fetch(`/api${path}`, {
    method,
    headers: body && !isForm ? { 'Content-Type': 'application/json' } : undefined,
    body: isForm ? body : body ? JSON.stringify(body) : undefined,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const d = data.detail
    const messages = Array.isArray(d) ? d.map((x) => (typeof x === 'string' ? x : x.msg)) : [d || `Request failed (${res.status})`]
    throw new ApiError(messages, res.status)
  }
  return data
}

const get = (path) => request('GET', path)
const post = (path, body) => request('POST', path, body)
const q = (params) => '?' + new URLSearchParams(Object.entries(params).filter(([, v]) => v != null)).toString()

export const api = {
  config: () => get('/config'),
  retrieve: () => post('/retrieve'),
  jobs: () => get('/jobs').then((r) => r.jobs),

  demoProfile: () => post('/profiles/demo'),
  uploadCv: (file) => {
    const form = new FormData()
    form.append('cv', file)
    return post('/profiles', form)
  },
  profile: (id) => get(`/profiles/${id}`),
  confirmProfile: (id, body) => post(`/profiles/${id}/confirm`, body),

  match: (profileId) => post('/match', { profile_id: profileId }),
  decisions: (profileId) => get('/decisions' + q({ profile_id: profileId })).then((r) => r.decisions),
  questions: (profileId, status) => get('/questions' + q({ profile_id: profileId, status })).then((r) => r.questions),
  answer: (questionId, answer) => post(`/questions/${questionId}/answer`, { answer }),

  draft: (draftId) => get(`/drafts/${draftId}`),
  prepare: (profileId, jobId) => post('/approvals', { profile_id: profileId, job_id: jobId }),
  approvals: (profileId, status) => get('/approvals' + q({ profile_id: profileId, status })).then((r) => r.approvals),
  approve: (id, hash) => post(`/approvals/${id}/approve`, { payload_hash: hash }),
  edit: (id, coverNote) => post(`/approvals/${id}/edit`, { cover_note: coverNote }),
  reject: (id) => post(`/approvals/${id}/reject`),
  execute: (id) => post(`/approvals/${id}/execute`),

  reconcile: (actionId) => post(`/actions/${actionId}/reconcile`),
  verifyAction: (actionId) => post(`/actions/${actionId}/verify`),
  verifyAll: (profileId) => post('/verify', { profile_id: profileId }).then((r) => r.verifications),
  report: (profileId) => get('/report' + q({ profile_id: profileId })),
  trace: (jobId, profileId) => get(`/trace/${jobId}` + q({ profile_id: profileId })),

  trustLatest: () => get('/trust').then((r) => r.tests),
  trustRun: (tests) => post('/trust/run', { tests }),
  trustMarkdown: () => fetch('/api/trust/summary.md').then((r) => r.text()),
}

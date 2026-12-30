import { t } from './locale.js'

// Mirror the API's allowlist before submission and before rendering any href.
const github = {
  pattern: '^https://github\\.com/[a-zA-Z0-9-]{1,39}/[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,99}/',
  example: 'https://github.com/owner/repo/',
}
const gitlab = {
  pattern: '^https://gitlab\\.com/(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}/){2,}-/',
  example: 'https://gitlab.com/group/project/-/',
}

function page(kind, label, site, path) {
  const commit = path === 'commit'
  const pattern = new RegExp(site.pattern + path + (commit ? '/(?:[0-9a-f]{40}|[0-9a-f]{64})$' : '/[1-9][0-9]{0,12}$'))
  return {
    kind, label, example: site.example + path + '/' + (commit ? 'a'.repeat(40) : '42'),
    accepts: url => typeof url === 'string' && url.length <= 300 && pattern.test(url),
  }
}

export const evidenceLinks = [
  page('pull-request', 'GitHub pull request', github, 'pull'),
  page('github-actions-run', 'GitHub Actions run', github, 'actions/runs'),
  page('github-issue', 'GitHub issue', github, 'issues'),
  page('github-commit', 'GitHub commit', github, 'commit'),
  page('gitlab-merge-request', 'GitLab merge request', gitlab, 'merge_requests'),
  page('gitlab-pipeline', 'GitLab pipeline', gitlab, 'pipelines'),
  page('gitlab-issue', 'GitLab issue', gitlab, 'issues'),
  page('gitlab-commit', 'GitLab commit', gitlab, 'commit'),
]

export const evidenceLink = kind => evidenceLinks.find(link => link.kind === kind)

const labels = {
  'pull-request': 'Pull request no GitHub',
  'github-actions-run': 'Execução do GitHub Actions',
  'github-issue': 'Issue no GitHub',
  'github-commit': 'Commit no GitHub',
  'gitlab-merge-request': 'Merge request no GitLab',
  'gitlab-pipeline': 'Pipeline do GitLab',
  'gitlab-issue': 'Issue no GitLab',
  'gitlab-commit': 'Commit no GitLab',
}
export function linkLabel(kind) {
  const label = evidenceLink(kind)?.label
  return t(label, labels[kind] || label)
}

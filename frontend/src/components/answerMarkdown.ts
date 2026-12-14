import MarkdownIt from 'markdown-it'
import type { Reference } from '../types'

// 只允许 Markdown 生成标签，禁止远程图片自动加载，外链在独立标签页中打开。
const md = new MarkdownIt({ html: false, breaks: true }).disable('image')
md.validateLink = url => /^https?:\/\//i.test(url)
md.renderer.rules.link_open = (tokens, i, options, env, renderer) => {
  tokens[i].attrSet('target', '_blank')
  tokens[i].attrSet('rel', 'noopener noreferrer')
  if (env) env.insideLink = true
  return renderer.renderToken(tokens, i, options)
}
md.renderer.rules.link_close = (tokens, i, options, env, renderer) => {
  if (env) env.insideLink = false
  return renderer.renderToken(tokens, i, options)
}

// 仅处理纯文本 token。代码、链接和用户输入中的 [数字] 保留原样。
md.renderer.rules.text = (tokens, i, _options, env) => {
  const escaped = md.utils.escapeHtml(tokens[i].content)
  const valid = env?.citations
  if (!(valid instanceof Set) || env?.insideLink) return escaped
  return escaped.replace(/\[(\d+)\]/g, (match, n: string) => {
    if (!valid.has(Number(n))) return match
    return `<button type="button" class="cite" data-no="${n}" aria-label="查看引用 ${n}">${match}</button>`
  })
}

export function renderAnswer(text: string, references: Reference[]) {
  return md.render(text, { citations: new Set(references.map(item => item.no)) })
}

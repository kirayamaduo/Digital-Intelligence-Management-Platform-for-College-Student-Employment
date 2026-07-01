import DOMPurify from 'dompurify'
import MarkdownIt from 'markdown-it'

const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: true,
})

export function normalizeAiText(text: string) {
  return (text || '')
    .replace(/\*\*([^*\n][\s\S]*?)\*\*/g, '$1')
    .replace(/__([^_\n][\s\S]*?)__/g, '$1')
    .replace(/[ \t]+\n/g, '\n')
    .trim()
}

export function renderAiMarkdown(text: string) {
  const html = md.render(normalizeAiText(text))
  return DOMPurify.sanitize(html, {
    USE_PROFILES: { html: true },
    ADD_ATTR: ['target', 'rel'],
  })
}

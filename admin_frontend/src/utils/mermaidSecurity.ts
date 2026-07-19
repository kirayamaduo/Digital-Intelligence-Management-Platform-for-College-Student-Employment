import DOMPurify from 'dompurify'

/** Sanitize Mermaid's SVG before it reaches any v-html sink. */
export function sanitizeMermaidSvg(svg: string): string {
  return DOMPurify.sanitize(svg, {
    USE_PROFILES: { svg: true, svgFilters: true },
    FORBID_TAGS: ['script', 'foreignObject', 'iframe', 'object', 'embed'],
    FORBID_ATTR: ['srcdoc'],
  })
}
